#!/usr/bin/env python3
"""Hermes Roster: incumbents per profile/alias and per auxiliary slot, from data.json + a weights file.

Two save levels:
  live        (default) `update` writes live.json (weights + selection). Temporary, does not touch Hermes.
  permanent   `update --apply` also writes to Hermes via `hermes config set`, only if the hermes CLI
              is detected: auxiliary.<slot>.{provider,model} and model_aliases.<alias>.{provider,model}.

  select    computes and prints (json | hermes), writes nothing.
  refresh   rebuilds data-<provider>.json (Nous or OpenRouter catalog + LLM-Stats scores)
  profiles  lists the detected Hermes profiles + their description (profile.yaml, else SOUL.md).
            A profile missing from data.json gets the weights of the default profile.
"""
import argparse, io, json, os, re, shutil, signal, subprocess, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
DATA = Path(__file__).resolve().parent.parent/'data'
WEIGHTS = DATA/'roster-weights.json'
from engine import Engine
import catalog

SKIP_SLOTS = {'web_extract'}                 # no longer an auxiliary LLM in Hermes (hermes_cli/config_defaults.py)


def find_hermes(explicit=None):
    cands = [explicit, os.environ.get('HERMES_BIN'), shutil.which('hermes')]
    homes = [os.environ.get('HERMES_HOME'), os.environ.get('LOCALAPPDATA') and Path(os.environ['LOCALAPPDATA'])/'hermes', Path.home()/'.hermes']
    for h in filter(None, homes):
        for n in ('hermes.exe', 'hermes'): cands.append(Path(h)/'bin'/n)
    for c in filter(None, cands):
        if Path(c).is_file(): return str(c)
    return None


def hermes_root(explicit=None):
    """Hermes root: --hermes-home, HERMES_HOME, %LOCALAPPDATA%/hermes, ~/.hermes (the one with a config.yaml first)."""
    homes = [Path(h) for h in (explicit, os.environ.get('HERMES_HOME'),
             os.environ.get('LOCALAPPDATA') and Path(os.environ['LOCALAPPDATA'])/'hermes', Path.home()/'.hermes') if h]
    return next((h for h in homes if (h/'config.yaml').is_file()), next((h for h in homes if h.is_dir()), None))


def describe(d):
    """Profile description: `description:` from profile.yaml, else the first paragraph of SOUL.md (200 chars max)."""
    y = d/'profile.yaml'
    if y.is_file():
        m = re.search(r'^description:[ \t]*(.*(?:\n[ \t]+\S.*)*)', y.read_text(encoding='utf-8', errors='replace'), re.M)   # + continuation lines
        txt = re.sub(r'^[>|][+-]?\s*', '', ' '.join(m.group(1).split())).strip('"\'') if m else ''
        if txt: return txt[:200]
    soul = d/'SOUL.md'
    if soul.is_file():
        for para in re.split(r'\n\s*\n', soul.read_text(encoding='utf-8', errors='replace')):
            para = ' '.join(l for l in para.splitlines() if not l.lstrip().startswith('#')).strip()
            if para: return para[:200]
    return ''


def discover_profiles(root):
    if not root: return []
    out = [{'name': 'default', 'description': describe(root)}] if root.is_dir() else []
    pdir = root/'profiles'
    for d in sorted(pdir.iterdir()) if pdir.is_dir() else []:
        if d.is_dir() and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', d.name): out.append({'name': d.name, 'description': describe(d)})
    return out


def discover_aux(root):
    """`auxiliary.<slot>` keys of the default profile's config.yaml (file order). Read-only."""
    f = root and Path(root)/'config.yaml'
    if not (f and f.is_file()): return []
    out, inside = [], False
    for line in f.read_text(encoding='utf-8', errors='replace').splitlines():
        if re.match(r'^\S', line) and not line.startswith('#'): inside = line.startswith('auxiliary:')
        m = inside and re.match(r'^  ([a-z][a-z0-9_]{0,63}):', line)
        if m and m.group(1) not in out: out.append(m.group(1))
    return out


def pick_providers(v):
    """'nous', ['nous', 'openrouter'] or 'all' -> list of known providers, without duplicates, in catalog order."""
    v = [v] if isinstance(v, str) else list(v)
    if 'all' in v: return list(catalog.PROVIDERS)
    bad = [k for k in v if k not in catalog.PROVIDERS]
    if bad or not v: raise ValueError('unknown provider: ' + ', '.join(bad or ['(empty list)']))
    return [k for k in catalog.PROVIDERS if k in v]


def hermes_provider(r):
    return catalog.PROVIDERS[r['src']]['hermes']


def data_path(provider, explicit=None):
    return Path(explicit) if explicit else DATA/('data.json' if provider == 'nous' else f'data-{provider}.json')


def merged_data(providers, explicit=None):
    """Merged data of the given providers (each model carries its provider in `src`)."""
    return catalog.merge([(k, json.loads(data_path(k, explicit).read_text(encoding='utf-8'))) for k in providers])


def load(a, extra=(), aux=()):
    path = Path(a.weights) if a.weights else WEIGHTS
    cfg = json.loads(path.read_text(encoding='utf-8')) if a.weights or path.is_file() else {'version': 1}
    providers = pick_providers(a.provider or cfg.get('providers') or cfg.get('provider') or ['nous'])
    data = merged_data(providers, a.data if len(providers) == 1 else None)
    if a.delta is not None: cfg['delta'] = a.delta
    eng = Engine(data)
    eng.add_profiles(extra)
    if aux and cfg.get('aux') is None:
        cfg['aux'] = {k: {'weights': eng.def_w('a', k)[:8], 'sat': eng.def_w('a', k)[8]} for k in aux}
    cfg.pop('provider', None)
    cfg['providers'] = providers
    return cfg, eng.run_selection(cfg)


def fragment(res):
    out = [f"# generated by roster.py, minimum gap {res['delta']:g}", 'auxiliary:']
    for slot, r in res['auxiliary'].items():
        if slot not in SKIP_SLOTS and r:
            out += [f'  {slot}:', f'    provider: {hermes_provider(r)}', f"    model: {r['id']}"]
            if r.get('fallback_id'): out += ['    fallback_chain:', f"      - provider: {catalog.PROVIDERS[r['fallback_src']]['hermes']}", f"        model: {r['fallback_id']}"]
    for p, t in res['profiles'].items():
        out += ['', f'# profile {p}', 'model_aliases:']
        for tier in res['aliases']:
            if t.get(tier): out += [f'  {tier}:', f'    model: {t[tier]["id"]}', f'    provider: {hermes_provider(t[tier])}']
    return '\n'.join(out)


def chain(r):
    """JSON value of fallback_chain (a list read as YAML by `hermes config set`)."""
    return json.dumps([{'provider': catalog.PROVIDERS[r['fallback_src']]['hermes'], 'model': r['fallback_id']}])


def plan(res, profiles):
    """[(profile, key, value)]: the profile's model_aliases (res['aliases'], in config order) + auxiliary slots. Aliases removed from the config are not deleted from Hermes."""
    out = []
    for p in profiles:
        if p not in res['profiles']: raise ValueError(f'unknown profile: {p}')
        for tier in res['aliases']:
            r = res['profiles'][p].get(tier)
            if r: out += [(p, f'model_aliases.{tier}.model', r['id']), (p, f'model_aliases.{tier}.provider', hermes_provider(r))]
        for slot, r in res['auxiliary'].items():
            if r and slot not in SKIP_SLOTS:
                out += [(p, f'auxiliary.{slot}.model', r['id']), (p, f'auxiliary.{slot}.provider', hermes_provider(r))]
                if r.get('fallback_id'): out.append((p, f'auxiliary.{slot}.fallback_chain', chain(r)))
    return out


def config_file(root, profile):
    return (root if profile == 'default' else root/'profiles'/profile)/'config.yaml'


def current_values(path, keys):
    """Current values (dotted keys, 3 levels max) read from a config.yaml.

    Scalars are read as text; a key whose value is a block sequence of
    mappings (e.g. auxiliary.<slot>.fallback_chain) is read as a list of
    dicts, so the save diff does not call it unset. Read-only.
    """
    if not path.is_file(): return {}
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    stack, out, i = [], {}, 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r'^(\s*)([A-Za-z0-9_.-]+):[ \t]*(.*?)\s*$', line)
        if not m or m.group(3).startswith('#'):
            i += 1
            continue
        ind = len(m.group(1))
        stack = [(ii, k) for ii, k in stack if ii < ind]
        v = m.group(3).split(' #')[0].strip().strip('"\'')
        key = '.'.join([k for _, k in stack] + [m.group(2)])
        if v == '':
            if key in keys:
                # block sequence of mappings: "- provider: x" / "  model: y"
                items, j = [], i + 1
                while j < len(lines):
                    lm = re.match(r'^(\s*)-\s*(.*?)\s*$', lines[j])
                    if not lm or len(lm.group(1)) <= ind:
                        break
                    entry, cur = {}, None
                    for part in (lm.group(2),):
                        if ':' in part:
                            k2, v2 = part.split(':', 1)
                            cur = k2.strip()
                            entry[cur] = v2.strip().strip('"\'')
                    # continuation lines of the same mapping
                    j += 1
                    while j < len(lines):
                        cm = re.match(r'^(\s+)([A-Za-z0-9_.-]+):\s*(.*?)\s*$', lines[j])
                        if not cm or len(cm.group(1)) <= ind + 2:
                            break
                        entry[cm.group(2).strip()] = cm.group(3).strip().strip('"\'')
                        j += 1
                    items.append(entry)
                    i = j - 1
                if items:
                    out[key] = items
            stack.append((ind, m.group(2)))
        elif key in keys:
            out[key] = v
        i += 1
    return out


def run_quiet(cmd, **kw):
    """subprocess.run that never opens a console window on Windows: a background server has no console, so every hermes.exe call would otherwise pop one."""
    if os.name == 'nt': kw['creationflags'] = kw.get('creationflags', 0) | subprocess.CREATE_NO_WINDOW
    return subprocess.run(cmd, **kw)


READER = """
import json, sys, yaml
out = {}
for profile, spec in json.load(sys.stdin).items():
    try: data = yaml.safe_load(open(spec['path'], encoding='utf-8')) or {}
    except OSError: data = {}
    vals = {}
    for key in spec['keys']:
        node = data
        for part in key.split('.'):
            node = node.get(part) if isinstance(node, dict) else None
        if node is not None: vals[key] = node
    out[profile] = vals
print(json.dumps(out))
"""


def read_current(py, spec, run=run_quiet):
    """{profile: {dotted key: value}} read with Hermes's own YAML parser (lists and mappings included), or None if that fails. `spec` is {profile: {path, keys}}."""
    r = run([py, '-c', READER], input=json.dumps(spec), capture_output=True, text=True, env={**os.environ, 'PYTHONUTF8': '1'})
    try: return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except (ValueError, IndexError): return None


def same(old, value):
    """True when the current value `old` (a string, or a list/mapping read from YAML) equals the planned string `value` (JSON for lists)."""
    if old is None: return False
    if isinstance(old, str): return old == value
    try: return old == json.loads(value)
    except ValueError: return False


def hcmd(exe, profile, *args):
    return [exe] + (['-p', profile] if profile != 'default' else []) + ['config', *args]


class ApplyError(RuntimeError):
    """Writing to Hermes could not start or failed; `code` is the CLI exit code."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def _yaml_set(data, key, value):
    """Set a dotted key in a ruamel round-trip document, creating intermediate
    mappings. Returns False when the path crosses a sequence."""
    segs = key.split('.')
    node = data
    for seg in segs[:-1]:
        if seg not in node:
            node[seg] = {}
        if not isinstance(node[seg], dict):
            return False
        node = node[seg]
    node[segs[-1]] = value
    return True


def _yaml_get(data, key):
    node = data
    for seg in key.split('.'):
        if not isinstance(node, dict) or seg not in node:
            return None
        node = node[seg]
    return node


def _apply_direct(path, steps, yaml_mod):
    """Rewrite a config.yaml with the settings, in place, atomically, then
    verify the result by parsing it. False when a path is unsupported."""
    try:
        if yaml_mod is None or not hasattr(yaml_mod, 'load'):
            import ruamel.yaml as _ry
            yaml_mod = _ry.YAML(typ='rt')
        norm = []
        for row in steps:
            _, key, val = row
            if isinstance(val, str):
                try:
                    parsed = json.loads(val)
                except ValueError:
                    parsed = None
                if isinstance(parsed, (list, dict)):
                    val = parsed
            norm.append((key, val))
        data = yaml_mod.load(path.read_text(encoding='utf-8')) or {}
        for key, val in norm:
            if not _yaml_set(data, key, val):
                return False
        buf = io.StringIO()
        yaml_mod.dump(data, buf)
        text = buf.getvalue()
        check = yaml_mod.load(text) or {}
        for key, val in norm:
            if _yaml_get(check, key) != val:
                return False
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_text(text, encoding='utf-8')
        os.replace(tmp, path)
        return True
    except Exception:
        return False


PYTHONS = {}


def launcher_python(exe):
    """Interpreter named by the shebang of the `hermes` launcher: the pip-generated .exe on Windows (the `#!` line sits in front of the embedded zip) or the script on POSIX. None when there is none or it goes through `env`."""
    try: head = Path(exe).resolve().read_bytes()[:200000]
    except OSError: return None
    m = re.search(rb'#!\s*([^\r\n\x00]+?)(?=[\r\n\x00]|PK\x03\x04|$)', head)
    return m.group(1).decode('utf-8', 'replace').strip('"') if m and not m.group(1).split()[0].endswith(b'/env') else None


def hermes_python(exe, run=run_quiet):
    """Interpreter that runs Hermes, found from the `hermes` executable itself: $HERMES_PYTHON, then the shebang of the launcher, then a python next to it. A candidate is kept only if it can import `hermes_cli.config`; None otherwise (the caller falls back to `hermes config set`). Cached per executable."""
    if exe in PYTHONS: return PYTHONS[exe]
    here = Path(exe).resolve().parent
    cands = [os.environ.get('HERMES_PYTHON'), launcher_python(exe), *(str(here/n) for n in ('python.exe', 'python3', 'python'))]
    for c in dict.fromkeys(x for x in cands if x and Path(x).is_file()):
        r = run([c, '-c', 'import hermes_cli.config'], capture_output=True, text=True)
        if r.returncode == 0: PYTHONS[exe] = c; return c
    PYTHONS[exe] = None
    return None


def apply_to_hermes(exe, steps, profiles, run=run_quiet, env=None, progress=None):
    """Backs up each config.yaml, then writes the settings.

    Fast path: every setting of a profile is written directly into its
    config.yaml (line-preserving edit, atomic replace, verified by re-parsing),
    so a write costs one process per profile instead of one `hermes config set`
    per setting. When a path crosses a sequence or a mapping would be replaced
    by a scalar, that profile falls back to one `hermes config set` per setting.
    Profiles run in parallel (one file each); concurrent writers on a single
    file would lose updates. Returns [{profile, path, backup}]; raises
    ApplyError. `progress(done, total)` is called as settings are written.
    """
    files = []
    try:
        import ruamel.yaml as _ry
        yaml_mod = _ry.YAML(typ='rt')
    except ImportError:
        yaml_mod = None
    # One resolution pass: the profiles directory next to the default config
    # (HERMES_HOME or ~/.hermes); a profile missing there falls back to the CLI.
    bases = [b for b in (os.environ.get('HERMES_HOME'), str(Path.home() / '.hermes')) if b]

    def profile_path(p):
        # le default vit à la racine, les autres dans profiles/<name>/ ; on ne
        # exige pas que tous les profils soient sous le même dossier
        for b in bases:
            b = Path(b)
            cand = (b / 'config.yaml') if p == 'default' else (b / 'profiles' / p / 'config.yaml')
            if cand.is_file():
                return cand
        return None

    for p in profiles:
        path = profile_path(p)
        if not (path and path.is_file()):
            r = run(hcmd(exe, p, 'path'), capture_output=True, text=True, env=env)
            lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
            path = Path(lines[-1]) if lines else None
        if not (path and path.is_file()): raise ApplyError(f'config not found for {p}: aborting, nothing written.', 4)
        bak = path.with_name(f'{path.name}.roster.bak-{time.strftime("%Y%m%dT%H%M%S")}')
        shutil.copy2(path, bak); print(f'backup: {bak}')
        files.append({'profile': p, 'path': str(path), 'backup': str(bak)})
    lock, done = threading.Lock(), [0]
    try:
        import ruamel.yaml as _ry
        yaml_mod = _ry.YAML(typ='rt')
    except ImportError:
        yaml_mod = None
    paths = {f['profile']: Path(f['path']) for f in files}

    def tick(n):
        with lock:
            done[0] += n
            if progress: progress(done[0], len(steps))

    def write(profile):
        mine = [x for x in steps if x[0] == profile]
        if _apply_direct(paths[profile], mine, None):
            tick(len(mine))
            return
        print(f'direct write unsupported for {profile}, falling back to hermes config set', file=sys.stderr)
        for p, key, val in mine:
            r = run(hcmd(exe, p, 'set', key, val if isinstance(val, str) else json.dumps(val)), capture_output=True, text=True, env=env)
            if r.returncode: raise ApplyError(f'failed [{p}] {key}: {(r.stderr or r.stdout).strip()[-300:]}', 5)
            tick(1)

    with ThreadPoolExecutor(max_workers=max(len(profiles), 1)) as pool:
        for f in [pool.submit(write, p) for p in profiles]: f.result()
    return files


def apply_selection(res, profiles, hermes_home=None, hermes=None, dry_run=True, run=run_quiet, progress=None):
    """Compares the selection `res` with the profiles' config.yaml and, unless dry_run, writes it through the hermes CLI.

    Only the settings that differ are written, and only profiles with a difference are backed up. Current values are read with Hermes's own YAML parser when its Python is found, else with a small text reader that cannot see lists (those settings then count as changed).

    Returns {'hermes', 'rows': [{profile, key, value, old, changed}], 'changed', 'applied', 'files': [{profile, path, backup, changes}]} (files only for the profiles written). Raises ApplyError when the hermes CLI is missing or a write fails, ValueError for an unknown profile.
    """
    exe = find_hermes(hermes)
    if not exe: raise ApplyError('hermes CLI not found (PATH, --hermes, HERMES_BIN, HERMES_HOME/bin): nothing written to Hermes.', 3)
    steps = plan(res, profiles)
    root = hermes_root(hermes_home)
    cur = {}
    if root:
        spec = {p: {'path': str(config_file(root, p)), 'keys': [k for q, k, _ in steps if q == p]} for p in profiles}
        py = hermes_python(exe, run)
        if py:
            cur = read_current(py, spec, run) or {}
        fill = {p: current_values(Path(v['path']), set(v['keys'])) for p, v in spec.items()}
        for p, vals in cur.items():
            for k, v in fill.get(p, {}).items():
                if vals.get(k) is None and v is not None:
                    vals[k] = v
        # lecture directe du fichier YAML pour les clés non résolues (listes)
        for p, v in spec.items():
            try:
                import ruamel.yaml
                y = ruamel.yaml.YAML(typ='rt')
                d = y.load(open(v['path'], encoding='utf-8')) or {}
            except Exception:
                continue
            for k in [k for q, k, _ in steps if q == p]:
                node = d; ok = True
                for seg in k.split('.'):
                    if isinstance(node, dict) and seg in node:
                        node = node[seg]
                    else:
                        ok = False; break
                if ok and node is not None:
                    cur.setdefault(p, {})[k] = node
    rows = [{'profile': p, 'key': k, 'value': v, 'old': None if o is None else (o if isinstance(o, str) else json.dumps(o)), 'changed': not same(o, v)}
            for p, k, v in steps for o in [cur.get(p, {}).get(k)]]
    files = []
    todo = [(r['profile'], r['key'], r['value']) for r in rows if r['changed']]
    if not dry_run and todo:
        env = {**os.environ, 'HERMES_HOME': str(root)} if hermes_home and root else None
        if progress: progress(0, len(todo))
        files = [{**f, 'changes': sum(r['changed'] for r in rows if r['profile'] == f['profile'])} for f in apply_to_hermes(exe, todo, [p for p in profiles if any(t[0] == p for t in todo)], run, env, progress)]
    return {'hermes': exe, 'rows': rows, 'changed': len(todo), 'applied': not dry_run, 'files': files}


def cmd_select(a):
    _, res = load(a)
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == 'json' else fragment(res))
    return 0


PIDFILE = DATA/'serve.json'
LOGFILE = DATA/'serve.log'


def serving(port, timeout=1.0):
    """True when a server answers on 127.0.0.1:port."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/state', timeout=timeout) as r: return r.status == 200
    except OSError: return False


def start_background(a, popen=subprocess.Popen, up=serving, wait=5.0):
    """Starts `serve` as a detached process: output in data/serve.log, pid and port in data/serve.json. Returns an exit code; 1 when the server does not answer within `wait` seconds."""
    if PIDFILE.is_file() and up(json.loads(PIDFILE.read_text(encoding='utf-8'))['port']):
        print(f"already running in the background (pid file {PIDFILE}); stop it with: roster.py stop"); return 0
    cmd = [sys.executable, str(Path(__file__).resolve()), 'serve', '--port', str(a.port)] + (['--weights', a.weights] if a.weights else []) + (['--hermes-home', a.hermes_home] if a.hermes_home else []) + (['--lan'] if a.lan else []) + (['--host', a.host] if a.host and a.host != '127.0.0.1' else [])
    detach = {'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    with open(LOGFILE, 'ab') as log: proc = popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **detach)
    PIDFILE.write_text(json.dumps({'pid': proc.pid, 'port': a.port}), encoding='utf-8')
    deadline = time.time() + wait
    while proc.poll() is None and time.time() < deadline:
        if up(a.port):
            print(f'Hermes Roster running in the background: http://127.0.0.1:{a.port}/ (pid {proc.pid}, log {LOGFILE}); stop it with: roster.py stop'); return 0
        time.sleep(.2)
    PIDFILE.unlink(missing_ok=True)
    if proc.poll() is None: proc.terminate()
    print(f'error: the server did not start, see {LOGFILE}', file=sys.stderr); return 1


def cmd_stop(a, kill=os.kill, up=serving):
    """Stops the background server recorded in data/serve.json. A pid whose port no longer answers is stale: the file is removed and nothing is killed."""
    if not PIDFILE.is_file(): print('no background server'); return 0
    info = json.loads(PIDFILE.read_text(encoding='utf-8'))
    try:
        if up(info['port']): kill(info['pid'], signal.SIGTERM); print(f"stopped (pid {info['pid']}, port {info['port']})")
        else: print('no server answers on the recorded port: stale pid file removed')
    finally: PIDFILE.unlink(missing_ok=True)
    return 0


def cmd_serve(a):
    """Serves the page and the compute API on 127.0.0.1; weights are read from and saved to the --weights file."""
    if a.background: return start_background(a)
    import server
    here = Path(__file__).parent
    root = hermes_root(a.hermes_home)
    info = lambda: {'detected': bool(find_hermes()), 'profiles': discover_profiles(root), 'aux': discover_aux(root)}
    apply = lambda res, profiles, dry_run, progress=None: apply_selection(res, profiles, a.hermes_home, None, dry_run, progress=progress)
    api = server.Api(merged_data, info, pick_providers, a.weights or WEIGHTS, here/'roster.html', apply)
    server.serve(api, a.port, a.host, a.lan)
    return 0


def refresh_provider(a, provider, base):
    """Rebuilds data-<provider>.json from the provider catalog (API or --catalog-file) and the LLM-Stats scores."""
    p = catalog.PROVIDERS[provider]
    if a.catalog_file: cat = json.loads(Path(a.catalog_file).read_text(encoding='utf-8'))
    else:
        key = os.environ.get(p['key_env'])
        print(f"GET {p['url']} " + ('with key' if key else f"without key ({p['key_env']} not set)"))
        cat = catalog.fetch(provider, key)
    d = catalog.build(provider, cat, Path(a.scores).read_text(encoding='utf-8'), base['prof'], base['auxspec'])
    d['fetched_at'] = time.strftime('%Y-%m-%d')
    out = data_path(provider, a.out)
    out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{out}: {d['n_scored']} models scored out of {d['n_nous']} entries ({', '.join(f'{k} {v}' for k, v in d['log'].items())})")


def cmd_refresh(a):
    """Refreshes the given provider, or every known provider when --provider is omitted. A failing provider does not stop the others; exit code 1 if any failed."""
    if not a.provider and (a.catalog_file or a.out):
        print('--catalog-file and --out need --provider', file=sys.stderr); return 2
    base = json.loads(data_path('nous').read_text(encoding='utf-8'))
    failed = []
    for provider in ([a.provider] if a.provider else sorted(catalog.PROVIDERS)):
        try: refresh_provider(a, provider, base)
        except Exception as e: failed.append(provider); print(f'{provider}: refresh failed: {e}', file=sys.stderr)
    return 1 if failed else 0


def cmd_profiles(a):
    found = discover_profiles(hermes_root(a.hermes_home))
    if not found: print('no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    txt = json.dumps({'version': 1, 'hermes_profiles': found, 'hermes_aux': discover_aux(hermes_root(a.hermes_home))}, indent=2, ensure_ascii=False)
    if a.out: Path(a.out).write_text(txt, encoding='utf-8'); print(f'{len(found)} profile(s) -> {a.out}')
    else: print(txt)
    return 0


def cmd_update(a, run=run_quiet):
    found = discover_profiles(hermes_root(a.hermes_home))
    if a.all and not found: print('--all: no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    if a.all: a.profile = [p['name'] for p in found]
    cfg, res = load(a, [p['name'] for p in found] + a.profile, discover_aux(hermes_root(a.hermes_home)))
    if found: cfg['hermes_profiles'] = found
    live = Path(a.live_file)
    live.write_text(json.dumps({'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'config': cfg, 'selection': res}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'live: {live} ({len(res["customized"])} customized entity(ies), gap {res["delta"]:g})')
    if not a.apply: return 0
    try: r = apply_selection(res, a.profile, a.hermes_home, a.hermes, a.dry_run, run)
    except ApplyError as e: print(e, file=sys.stderr); return e.code
    print(f'hermes: {r["hermes"]}\nprofiles: {", ".join(a.profile)} · {len(r["rows"])} settings' + (' · dry-run' if a.dry_run else ''))
    for x in r['rows']:
        print(f'  [{x["profile"]}] {x["key"]}: ' + (f'{x["value"]} (unchanged)' if not x['changed'] else f'{x["old"] if x["old"] is not None else "(missing)"} -> {x["value"]}'))
    print(f'{r["changed"]} change(s) out of {len(r["rows"])}')
    if r['applied']:
        import server
        server.atomic_json(server.snapshot_path(a.weights or WEIGHTS), cfg)
        print('permanent: written to Hermes.')
    return 0


def remove_key(path, section, name):
    """Supprime config[section][name] d'un fichier YAML, avec sauvegarde."""
    import ruamel.yaml
    p = Path(path)
    if not p.is_file(): return False
    y = ruamel.yaml.YAML(typ='rt')
    data = y.load(p.read_text(encoding='utf-8')) or {}
    if section not in data or name not in data[section]: return False
    bak = p.with_name(p.name + '.roster.bak-' + time.strftime('%Y%m%dT%H%M%S'))
    shutil.copy2(p, bak)
    del data[section][name]
    tmp = p.with_name(p.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f: y.dump(data, f)
    os.replace(tmp, p)
    return True


def cmd_remove(a):
    root = Path(a.hermes_home) if a.hermes_home else Path(os.environ.get('HERMES_HOME') or (Path.home() / '.hermes'))
    if a.all: profs = [x['name'] for x in discover_profiles(root)]
    else: profs = a.profile or ['default']
    section = 'model_aliases' if a.type == 'alias' else 'auxiliary'
    done = 0
    for p in profs:
        path = root / 'config.yaml' if p == 'default' else root / 'profiles' / p / 'config.yaml'
        if not path.is_file(): print(f'  [{p}] no config'); continue
        if remove_key(path, section, a.name): done += 1; print(f'  [{p}] removed {section}.{a.name}')
        else: print(f'  [{p}] {section}.{a.name} not found')
    print(f'{done} profile(s) updated')
    return 0 if done else 1


def cmd_revert(a):
    """Puts the weights of the given profiles and slots, in the weights file, back to the values saved by the last write to Hermes (see `server.snapshot_path`). An entity missing from that snapshot returns to its default. With no --profile and no --slot, every profile and slot is reverted. Exit code 3 when nothing was ever saved."""
    import server
    w = Path(a.weights or WEIGHTS); snap = server.snapshot_path(w)
    if not snap.is_file(): print(f'nothing saved yet ({snap.name} missing): write to Hermes first', file=sys.stderr); return 3
    cur = json.loads(w.read_text(encoding='utf-8')) if w.is_file() else {'version': 2}
    old = json.loads(snap.read_text(encoding='utf-8'))
    everything = not (a.profile or a.slot)
    for sect, ids in (('profiles', a.profile or []), ('aux', a.slot or [])):
        if everything: ids = sorted(set(cur.get(sect, {})) | set(old.get(sect, {})))
        elif ids and sect not in cur and sect == 'aux': print('the weights file has no aux section: slots keep their defaults', file=sys.stderr); continue
        for i in ids:
            if i in old.get(sect, {}): cur.setdefault(sect, {})[i] = old[sect][i]
            else: cur.get(sect, {}).pop(i, None)
    server.atomic_json(w, cur)
    print(f'{w}: reverted {"everything" if everything else ", ".join((a.profile or []) + (a.slot or []))} to the weights of the last write to Hermes')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('select', 'update'):
        s = sub.add_parser(name)
        s.add_argument('--weights', help='weights file (default: data/roster-weights.json if it exists, else the default weights)')
        s.add_argument('--data', help='data file (default: data.json for nous, data-<provider>.json otherwise)')
        s.add_argument('--provider', action='append', choices=sorted(catalog.PROVIDERS) + ['all'], help='models provider, repeatable or "all": all given providers are candidates (default: providers of the weights file, else nous)')
        s.add_argument('--delta', type=float, help='minimum gap between aliases (overrides the file value)')
        if name == 'select': s.add_argument('--format', choices=('json', 'hermes'), default='json')
        else:
            s.add_argument('--live-file', default=str(DATA/'live.json'))
            s.add_argument('--apply', action='store_true', help='permanent save into Hermes (if the CLI is detected)')
            s.add_argument('--dry-run', action='store_true', help='with --apply: print without writing to Hermes')
            s.add_argument('--profile', action='append', help='target Hermes profile (repeatable, default: default)')
            s.add_argument('--all', action='store_true', help='all profiles at once')
            s.add_argument('--hermes', help='path to the hermes CLI')
            s.add_argument('--hermes-home', help='Hermes root (default: detected)')
    rf = sub.add_parser('refresh', help='rebuild the catalog of one provider, or of all providers when --provider is omitted')
    rf.add_argument('--provider', choices=sorted(catalog.PROVIDERS), help='provider to refresh (default: all providers)')
    rf.add_argument('--scores', default=str(DATA/'llmstats.txt'), help='LLM-Stats scores (name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health)')
    rf.add_argument('--catalog-file', help='already downloaded catalog JSON (else GET; key in NOUS_API_KEY / OPENROUTER_API_KEY); requires --provider')
    rf.add_argument('--out', help='output file (default: data/data.json for nous, data/data-<provider>.json otherwise); requires --provider')
    sv = sub.add_parser('serve', help='serve the web page and its compute API locally')
    sv.add_argument('--port', type=int, default=8765)
    sv.add_argument('--weights', help='weights file read at startup and updated by the page (default: data/roster-weights.json)')
    sv.add_argument('--hermes-home', help='Hermes root (default: detected)')
    sv.add_argument('--background', action='store_true', help='run detached (log in data/serve.log) instead of blocking; stop it with `stop`')
    sv.add_argument('--host', default='127.0.0.1', help='interface to bind (default: 127.0.0.1)')
    sv.add_argument('--lan', action='store_true', help='listen on all interfaces (unauthenticated: the bind is the exposure control)')
    sub.add_parser('stop', help='stop the server started with `serve --background`')
    rv = sub.add_parser('revert', help='put weights back to those of the last write to Hermes (all profiles and slots unless --profile/--slot is given)')
    rv.add_argument('--weights', help='weights file (default: data/roster-weights.json)')
    rv.add_argument('--profile', action='append', help='profile to revert (repeatable)')
    rv.add_argument('--slot', action='append', help='auxiliary slot to revert (repeatable)')
    rm = sub.add_parser('remove', help='remove an alias or an auxiliary slot from the Hermes configs (with backup)')
    rm.add_argument('type', choices=['alias', 'aux'])
    rm.add_argument('name')
    rm.add_argument('--profile', action='append')
    rm.add_argument('--all', action='store_true')
    rm.add_argument('--hermes-home')
    pr = sub.add_parser('profiles'); pr.add_argument('--hermes-home'); pr.add_argument('--out', help='write this JSON file (to import into the page)')
    a = ap.parse_args(argv)
    if a.cmd == 'update': a.profile = a.profile or ['default']
    try:
        return {'select': cmd_select, 'update': cmd_update, 'profiles': cmd_profiles, 'remove': cmd_remove, 'refresh': cmd_refresh, 'serve': cmd_serve, 'stop': cmd_stop, 'revert': cmd_revert}[a.cmd](a)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'error: {e}', file=sys.stderr); return 1


if __name__ == '__main__':
    sys.exit(main())
