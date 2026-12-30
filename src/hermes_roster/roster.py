#!/usr/bin/env python3
"""Hermes Roster: incumbents per profile/alias and per auxiliary slot, from the data files + a weights file.

Two save levels:
  live        (default) `update` writes live.json (weights + selection). Temporary, does not touch Hermes.
  permanent   `update --apply` also writes to Hermes (see hermes.py), only if the hermes CLI is detected:
              auxiliary.<slot>.{provider,model,fallback_chain} and model_aliases.<alias>.{provider,model}.

  select    computes and prints (json | hermes), writes nothing.
  refresh   rebuilds data-<provider>.json (Nous or OpenRouter catalog + LLM-Stats scores)
  profiles  lists the detected Hermes profiles + their description (profile.yaml, else SOUL.md).
            A profile missing from the Hermes list gets the weights of the default profile.
  serve     starts the web app (server.py) on 127.0.0.1; `stop` stops a background one.
  revert    puts weights back to those of the last write to Hermes.
  remove    removes an alias, an auxiliary slot or a staff key from the Hermes configs.
"""
import argparse, calendar, contextlib, io, json, os, re, shutil, signal, subprocess, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path

from . import catalog
from . import hermes
from . import llmstats
from . import autopilot
from . import store
from .providers import new_refresh
from .engine import Engine, check_staff_key


def weights_file(a):
    """Weights file of the CLI options `a`: --weights, else <data>/roster-weights.json."""
    if a.weights: return Path(a.weights)
    return store.default_weights()


def provider_list(v):
    """argparse type of --providers: 'a,b,c' -> ['a', 'b', 'c'] (duplicates dropped); each must be a known provider or 'all'."""
    out = list(dict.fromkeys(x.strip() for x in v.split(',') if x.strip()))
    bad = [x for x in out if x != 'all' and x not in catalog.PROVIDERS]
    if bad or not out: raise argparse.ArgumentTypeError('unknown provider: ' + ', '.join(bad or ['(empty list)']) + ' (known: ' + ', '.join(catalog.PROVIDERS) + ')')
    return out


def hermes_providers(a):
    """Known providers (see providers.py) that the Hermes config uses, in catalog order; [] when no Hermes root is found or none matches."""
    names = hermes.configured_providers(hermes.hermes_root(getattr(a, 'hermes_home', None)))
    return [k for k, p in catalog.PROVIDERS.items() if p.hermes in names]


AXES = {'reasoning': 0, 'preference': 1, 'coding': 2, 'agents': 3, 'vision': 4, 'longctx': 5, 'long_context': 5, 'domains': 6, 'economy': 7}


def axis_overrides(pairs):
    """`--axis coding=0.5 --axis economy=0.2` -> {2: 0.5, 7: 0.2}; ValueError on an unknown axis or a bad number."""
    out = {}
    for p in pairs or []:
        if '=' not in p: raise ValueError(f'--axis expects name=value, got {p!r}')
        k, v = p.split('=', 1)
        name = k.strip().lower().replace('-', '_')
        if name not in AXES: raise ValueError(f'unknown axis {k.strip()!r}; one of: ' + ', '.join(sorted(set(AXES) - {'long_context'})))
        try: val = float(v)
        except ValueError: raise ValueError(f'--axis {k.strip()}: {v.strip()!r} is not a number')
        if val < 0: raise ValueError(f'--axis {k.strip()}: a weight cannot be negative')
        if val > 1: raise ValueError(f'--axis {k.strip()}: a weight is at most 1')
        out[AXES[name]] = val
    return out


def apply_axes(cfg, ov, names, base):
    """Writes the `--axis` overrides into the weights of the named profiles — the config's weights when it has some, the profile's calibrated weights otherwise — for this run only."""
    profs = cfg.setdefault('profiles', {})
    for name in names:
        w = list((profs.get(name) or {}).get('weights') or base(name))
        for i, v in ov.items(): w[i] = v
        profs.setdefault(name, {})['weights'] = w
    return cfg


def staff_overrides(pairs):
    """`--set team.review` -> ['team.review']: the staff keys to elect for this run. ValueError on a bad key (see `engine.check_staff_key`)."""
    out = []
    for p in pairs or []:
        key = p.strip()
        check_staff_key(key)
        if key not in out: out.append(key)
    return out


def load(a, extra=(), aux=()):
    """(weights config, selection) for the CLI options `a`: providers, weights file, delta, `--axis` overrides, extra profiles and default slots."""
    path = weights_file(a)
    cfg = json.loads(path.read_text(encoding='utf-8')) if a.weights or path.is_file() else {'version': 1}
    providers = store.pick_providers(a.providers or cfg.get('providers') or cfg.get('provider') or [k for k in hermes_providers(a) if store.data_path(k).is_file()] or ['nous'])
    data = store.merged_data(providers, a.data if len(providers) == 1 else None)
    free_only = [k for k in store.pick_providers(getattr(a, 'free_only', None) or cfg.get('free_only') or []) if k in providers] if (getattr(a, 'free_only', None) or cfg.get('free_only')) else []
    if a.delta is not None: cfg['delta'] = a.delta
    eng = Engine(data, free_only)
    eng.add_profiles(extra)
    if getattr(a, 'axis', None):
        named = [p for p in (getattr(a, 'profile', None) or []) if p]
        apply_axes(cfg, axis_overrides(getattr(a, 'axis', None)), named or list(cfg.get('profiles') or eng.PW), lambda n: eng.def_w('p', n)[:8])
    if aux and cfg.get('aux') is None:
        cfg['aux'] = {k: {'weights': eng.def_w('a', k)[:8], 'sat': eng.def_w('a', k)[8]} for k in aux}
    pov = staff_overrides(getattr(a, 'set', None))
    for k in pov: cfg.setdefault('staff', {}).setdefault(k, {})
    cfg.pop('provider', None)
    cfg['providers'] = providers
    cfg['free_only'] = free_only
    return cfg, eng.run_selection(cfg)


def staff_fragment(staff):
    """YAML lines of the elected staff keys, written at the root of config.yaml: one mother key per branch, the elected model under `model` (under `default` for the key `model`; the key `cron` writes `model` and `model_provider`) and its provider."""
    tree = {}
    for key in sorted(staff or {}):
        r = staff[key]
        if not r: continue
        node = tree
        segs = key.split('.')
        for s in segs[:-1]: node = node.setdefault(s, {})
        node[segs[-1]] = ('card', r, key)
    lines = []
    def rec(node, ind):
        for k, v in node.items():
            if isinstance(v, dict) and v: lines.append(f'{ind}{k}:'); rec(v, ind + '  ')
            else:
                r = v[1]
                lines.append(f'{ind}{k}:')
                lines.append(f"{ind}  {'default' if v[2] == 'model' else 'model'}: {r['id']}")
                lines.append(f"{ind}  {'model_provider' if v[2] == 'cron' else 'provider'}: {hermes.hermes_provider(r)}")
    rec(tree, '')
    return lines


def fragment(res):
    out = [f"# generated by roster.py, minimum gap {res['delta']:g}", 'auxiliary:']
    for slot, r in res['auxiliary'].items():
        if slot not in hermes.SKIP_SLOTS and r:
            out += [f'  {slot}:', f'    provider: {hermes.hermes_provider(r)}', f"    model: {r['id']}"]
            if r.get('chain'): out += ['    fallback_chain:'] + [l for c in r['chain'] for l in (f"      - provider: {catalog.PROVIDERS[c['src']].hermes}", f"        model: {c['id']}")]
    for p, t in res['profiles'].items():
        out += ['', f'# profile {p}', 'model_aliases:']
        for tier in res['aliases']:
            if t.get(tier): out += [f'  {tier}:', f'    model: {t[tier]["id"]}', f'    provider: {hermes.hermes_provider(t[tier])}']
    if res.get('staff') and any(res['staff'].values()):
        out += [''] + staff_fragment(res['staff'])
    return '\n'.join(out)


def cmd_select(a):
    _, res = load(a)
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == 'json' else fragment(res))
    return 0


def roster_cmd():
    """The command that runs this CLI again: the `roster` entry point on the PATH when installed, else this file under the current interpreter (a clone run as `python …/roster.py`)."""
    exe = shutil.which('roster')
    if exe: return [exe]
    return [sys.executable, str(Path(sys.argv[0]).resolve())] if sys.argv[0].endswith('.py') else [sys.argv[0]]


def serving(port, timeout=1.0):
    """True when a server answers on 127.0.0.1:port."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/state', timeout=timeout) as r: return r.status == 200
    except OSError: return False


def start_background(a, popen=subprocess.Popen, up=serving, wait=5.0):
    """Starts `serve` as a detached process: output in data/serve.log, pid and port in data/serve.json. Returns an exit code; 1 when the server does not answer within `wait` seconds."""
    pidfile, logfile = store.data_dir()/'serve.json', store.data_dir()/'serve.log'
    if pidfile.is_file() and up(json.loads(pidfile.read_text(encoding='utf-8'))['port']):
        print(f"already running in the background (pid file {pidfile}); stop it with: roster stop"); return 0
    cmd = roster_cmd() + ['serve', '--port', str(a.port)] + (['--weights', a.weights] if a.weights else []) + (['--hermes-home', a.hermes_home] if a.hermes_home else []) + (['--lan'] if a.lan else []) + (['--host', a.host] if a.host and a.host != '127.0.0.1' else [])
    detach = {'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    with open(logfile, 'ab') as log: proc = popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **detach)
    pidfile.write_text(json.dumps({'pid': proc.pid, 'port': a.port}), encoding='utf-8')
    deadline = time.time() + wait
    while proc.poll() is None and time.time() < deadline:
        if up(a.port):
            print(f'Hermes Roster running in the background: http://127.0.0.1:{a.port}/ (pid {proc.pid}, log {logfile}); stop it with: roster stop'); return 0
        time.sleep(.2)
    pidfile.unlink(missing_ok=True)
    if proc.poll() is None: proc.terminate()
    print(f'error: the server did not start, see {logfile}', file=sys.stderr); return 1


def cmd_stop(a, kill=os.kill, up=serving):
    """Stops the background server recorded in data/serve.json. A pid whose port no longer answers is stale: the file is removed and nothing is killed."""
    PIDFILE = store.data_dir()/'serve.json'
    if not PIDFILE.is_file(): print('no background server'); return 0
    info = json.loads(PIDFILE.read_text(encoding='utf-8'))
    try:
        if up(info['port']): kill(info['pid'], signal.SIGTERM); print(f"stopped (pid {info['pid']}, port {info['port']})")
        else: print('no server answers on the recorded port: stale pid file removed')
    finally: PIDFILE.unlink(missing_ok=True)
    return 0

def scores_op(a):
    """The scores refresh of an autopilot pass: incremental (`--max-age 7`), local file only (the CI that produced artifacts is gone), quiet; raises with the CLI output on failure."""
    def run():
        ns = argparse.Namespace(scores=str(getattr(a, 'scores', None) or store.data_dir()/'llmstats.json'), max_age=7, all=False, fetch=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf): code = cmd_refresh_scores(ns)
        txt = ' '.join(buf.getvalue().split())
        if code: raise RuntimeError(txt.removeprefix('error: ') or 'scores refresh failed')
        return 'scores refreshed · ' + txt.rsplit(': ', 1)[-1][:200] if txt else 'scores refreshed'
    return run


def autopilot_ops(a):
    """(refresh, select, apply, scores) for an autopilot pass: the same steps as `refresh`, `update --apply`, and the slow scores refresh."""
    root = hermes.hermes_root(a.hermes_home)
    def select(cfg, names):
        eng = Engine(store.merged_data(names), [k for k in (cfg.get('free_only') or []) if k in names])
        eng.add_profiles([p['name'] for p in ((cfg.get('hermes_profiles') or hermes.discover_profiles(root)))])
        return eng.run_selection({**cfg, 'providers': names})
    return (lambda names: web_refresh(a, names)), select, (lambda res, profiles: hermes.apply_selection(res, profiles, a.hermes_home, None, False)), scores_op(a)


UNIT_NAME = 'roster-autopilot.service'


def unit_path():
    """The user unit that keeps the autopilot alive across reboots: ~/.config/systemd/user/roster-autopilot.service."""
    return Path.home()/'.config/systemd/user'/UNIT_NAME


def has_systemd():
    """True when this machine can supervise the daemon with a user unit."""
    return bool(shutil.which('systemctl')) and Path('/run/systemd/system').is_dir()


def systemd_user(*args, run=subprocess.run):
    """Runs `systemctl --user ...` and returns (ok, message)."""
    try: p = run(['systemctl', '--user', *args], capture_output=True, text=True)
    except OSError as e: return False, str(e)
    return p.returncode == 0, (p.stderr or p.stdout or '').strip()


def install_unit(a):
    """Installs and starts the user unit that runs the autopilot, so it survives a reboot without `serve`; returns an exit code."""
    if not has_systemd():
        print('error: no systemd on this machine, run the daemon with --background and a supervisor of your own', file=sys.stderr); return 1
    weights = weights_file(a).resolve()
    exe = ' '.join(roster_cmd())
    env = [f'Environment=PATH={os.environ.get("ROSTER_UNIT_PATH") or "/home/" + os.environ.get("USER", "") + "/.local/bin:/usr/local/bin:/usr/bin:/bin"}']
    home = hermes.hermes_root(a.hermes_home)
    if home: env.append(f'Environment=HERMES_HOME={home}')
    text = f"""[Unit]
Description=Hermes Roster autopilot
After=network.target

[Service]
Type=simple
{chr(10).join(env)}
ExecStart={exe} autopilot --weights {weights}{f' --hermes-home {a.hermes_home}' if a.hermes_home else ''}
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
"""
    p = unit_path(); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding='utf-8')
    ok, msg = systemd_user('daemon-reload')
    if not ok: print(f'error: {msg}', file=sys.stderr); return 1
    ok, msg = systemd_user('enable', '--now', UNIT_NAME)
    if not ok: print(f'error: {msg}', file=sys.stderr); return 1
    linger = subprocess.run(['loginctl', 'show-user', os.environ.get('USER', ''), '-p', 'Linger', '--value'], capture_output=True, text=True).stdout.strip()
    if linger != 'yes':
        r = subprocess.run(['loginctl', 'enable-linger', os.environ.get('USER', '')], capture_output=True, text=True)
        print('linger: ' + ('enabled' if r.returncode == 0 else 'could not be enabled (' + (r.stderr or '').strip() + '): the unit will start at your next login, not at boot'))
    print(f'{UNIT_NAME} installed and started ({p}); it now survives a reboot, with or without `serve`')
    return 0


def uninstall_unit():
    """Stops and removes the user unit; returns an exit code."""
    p = unit_path()
    if p.is_file():
        systemd_user('disable', '--now', UNIT_NAME)
        p.unlink()
        systemd_user('daemon-reload')
        print(f'{UNIT_NAME} removed')
    else: print('no autopilot unit installed')
    return 0


def start_autopilot(a, quiet=False, popen=subprocess.Popen, wait=5.0):
    """Starts the autopilot as a detached process of its own: output in data/autopilot.log, pid in the state file (`autopilot.json` next to the weights). Returns an exit code."""
    st_path = autopilot.state_path(weights_file(a))
    st = autopilot.read(st_path)
    if st['running']:
        if not quiet: print(f"autopilot already running (pid {st['pid']}); stop it with: roster autopilot --stop")
        return 0
    if unit_path().is_file() and has_systemd():
        ok, msg = systemd_user('start', UNIT_NAME)
        if not quiet: print(msg or ('autopilot started by ' + UNIT_NAME if ok else msg))
        return 0 if ok else 1
    st['enabled'] = True; autopilot.write(st_path, st)
    cmd = roster_cmd() + ['autopilot', '--weights', str(weights_file(a))] + (['--hermes-home', a.hermes_home] if a.hermes_home else []) + (['--every', str(a.every)] if getattr(a, 'every', None) else [])
    detach = {'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    aplog = store.data_dir()/'autopilot.log'
    with open(aplog, 'ab') as log: proc = popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **detach)
    deadline = time.time() + wait
    while proc.poll() is None and time.time() < deadline:
        if autopilot.alive(proc.pid):
            if not quiet: print(f'autopilot running in the background (pid {proc.pid}, log {aplog}); stop it with: roster autopilot --stop')
            return 0
        time.sleep(.1)
    if proc.poll() is None: proc.terminate()
    print(f'error: the autopilot did not start, see {aplog}', file=sys.stderr); return 1


def autopilot_daemon(action, a):
    """Starts or stops the autopilot daemon on behalf of the page; returns (ok, message) for the API."""
    st_path = autopilot.state_path(weights_file(a))
    st = autopilot.read(st_path)
    if unit_path().is_file() and has_systemd():
        ok, msg = systemd_user('start' if action == 'start' else 'stop', UNIT_NAME)
        return ok, msg or ('autopilot started' if action == 'start' else 'autopilot stopped')
    if action == 'start':
        if st['running']: return True, f'autopilot already running (pid {st["pid"]})'
        ok = start_autopilot(a, quiet=True) == 0
        return ok, 'autopilot started' if ok else f'the autopilot did not start, see {store.data_dir()/"autopilot.log"}'
    if not st['running']: return True, 'autopilot was not running'
    pid = st['pid']
    try: os.kill(int(pid), signal.SIGTERM)
    except OSError as e: return False, f'cannot stop the autopilot: {e}'
    st = autopilot.read(st_path); st['pid'] = None; st['enabled'] = False; autopilot.write(st_path, st)
    return True, f'autopilot stopped (pid {pid})'


def cmd_autopilot(a):
    """Runs the autopilot: `--status` prints its state, `--stop` stops the daemon, `--background` starts it detached, otherwise it runs the loop in the foreground. It needs neither `serve` nor the page."""
    store.ensure_layout(hermes_root=hermes.hermes_root(a.hermes_home))
    store.load_env(store.env_file())
    st_path = autopilot.state_path(weights_file(a))
    if a.status:
        st = autopilot.read(st_path)
        sup = ('unit ' + UNIT_NAME) if unit_path().is_file() and has_systemd() else 'detached process'
        every_h = st['scores_every'] / 3600
        last = time.strftime('%Y-%m-%d %H:%M', time.localtime(st['last_scores'])) if st.get('last_scores') else 'never'
        print(f"autopilot: {'on' if st['enabled'] else 'off'}, every {st['minutes']} min, profiles {', '.join(st['profiles']) or '-'}, daemon {('alive (pid %s)' % st['pid']) if st['running'] else 'not running'}, supervisor {sup}")
        print(f"  scores: {'never' if not every_h else f'every {every_h:g} h'}, last refresh {last}")
        print(f"  last pass: {st['last_result'] or 'none'}")
        print(f"  next pass: {time.strftime('%Y-%m-%d %H:%M', time.localtime(st['next_run'])) if st['enabled'] else 'not scheduled'}")
        return 0
    if a.uninstall: return uninstall_unit()
    if a.stop:
        if unit_path().is_file() and has_systemd():
            ok, msg = systemd_user('stop', UNIT_NAME)
            st = autopilot.read(st_path); st['pid'] = None; st['enabled'] = False; autopilot.write(st_path, st)
            print(msg or ('stopped' if ok else 'error')); return 0 if ok else 1
        st = autopilot.read(st_path)
        if not st['running']: print('no autopilot daemon'); return 0
        pid = st['pid']
        try: os.kill(int(pid), signal.SIGTERM)
        except OSError as e: print(f'error: {e}', file=sys.stderr); return 1
        st = autopilot.read(st_path); st['pid'] = None; st['enabled'] = False; autopilot.write(st_path, st)
        print(f'stopped (pid {pid})')
        return 0
    st = autopilot.read(st_path)
    if a.minutes is not None:
        if not autopilot.MIN_MINUTES <= a.minutes <= autopilot.MAX_MINUTES:
            print(f'error: --minutes must be {autopilot.MIN_MINUTES}..{autopilot.MAX_MINUTES}', file=sys.stderr); return 2
        st['minutes'] = a.minutes
    if a.profiles: st['profiles'] = [x.strip() for x in a.profiles.split(',') if x.strip()] or st['profiles']
    if a.scores_every is not None:
        if not 0 <= a.scores_every <= 168:
            print('error: --scores-every must be 0..168 hours', file=sys.stderr); return 2
        st['scores_every'] = int(a.scores_every * 3600)
    if a.install:
        autopilot.write(st_path, st)
        return install_unit(a)
    st['enabled'] = True; autopilot.write(st_path, st)
    if a.background: return start_autopilot(a)
    refresh, select, apply, scores = autopilot_ops(a)
    autopilot.loop(st_path, weights_file(a), refresh, select, apply, every=a.every, log=lambda m: print(m, flush=True), refresh_scores=scores)
    return 0


def web_remove(doc, hermes_home):
    """Handler of the web app's remove route: {type, name, profiles?, all?} -> {ok, removed, out}. With all:true, ok is true once the operation completed, even when the key was not in any config (removed 0); otherwise ok means something was removed."""
    root = hermes.hermes_root(hermes_home)
    if not root: raise ValueError('no Hermes root found (--hermes-home?)')
    done, lines = hermes.remove_entries(root, doc.get('type', 'alias'), str(doc.get('name', '')), None if doc.get('all') else (doc.get('profiles') or ['default']))
    return {'ok': done > 0 or bool(doc.get('all')), 'removed': done, 'out': '\n'.join(lines)}


def web_refresh(a, names):
    """Refreshes the given providers for the page (scores file `a.scores`, else `<data>/llmstats.json`); returns what the CLI printed. A failure raises RuntimeError with its reason."""
    scores = Path(getattr(a, 'scores', None) or store.data_dir()/'llmstats.json')
    if not scores.is_file(): raise RuntimeError(f'scores file not found: {scores} (LLM Stats scores, see docs/user/cli.md)')
    ns = argparse.Namespace(scores=str(scores), catalog_file=None, out=None)
    buf = io.StringIO()
    new_refresh()
    with contextlib.redirect_stdout(buf):
        for k in names:
            try: refresh_provider(ns, k)
            except Exception as e: raise RuntimeError(f'{k}: refresh failed: {e}') from e
    return buf.getvalue()


def web_scores_key(doc):
    """Stores the LLM Stats key the page submits in roster's `.env` file (mode 600) and in the running process, so the next refresh and the CLI both read it; the key is never logged nor returned. A single token of 8 to 200 characters is expected."""
    key = doc.get('key')
    if not isinstance(key, str): raise ValueError('key: string expected')
    key = key.strip()
    if not 8 <= len(key) <= 200 or any(c.isspace() for c in key): raise ValueError('key: a single token of 8 to 200 characters expected')
    store.set_env_var(store.env_file(), 'LLMSTATS_API_KEY', key)
    os.environ['LLMSTATS_API_KEY'] = key
    return {'ok': True}


def scores_ready():
    """True when an LLM Stats key is available, re-reading the `.env` file first so a key added while the server runs is picked up on the next page load."""
    store.load_env(store.env_file())
    return bool(os.environ.get('LLMSTATS_API_KEY'))


def web_refresh_scores(a):
    """Refreshes the scores file from the LLM Stats API, reading every model whatever its age (the page button is an explicit request), then rebuilds the data of every provider that has a data file; returns what was printed. A failure raises RuntimeError with its reason."""
    store.load_env(store.env_file())
    ns = argparse.Namespace(scores=str(getattr(a, 'scores', None) or store.data_dir()/'llmstats.json'), max_age=0, all=True, fetch=getattr(a, 'fetch', False))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        if cmd_refresh_scores(ns): raise RuntimeError(buf.getvalue().strip() or 'LLM Stats refresh failed')
    return buf.getvalue() + web_refresh(a, [k for k in catalog.PROVIDERS if store.data_path(k).is_file()])


def cmd_serve(a):
    """Serves the page and its compute API on 127.0.0.1; weights are read from and saved to the --weights file."""
    store.ensure_layout(hermes_root=hermes.hermes_root(a.hermes_home))
    store.load_env(store.env_file())
    if a.background: return start_background(a)
    from . import server
    from importlib import resources as _resources
    root = hermes.hermes_root(a.hermes_home)
    info = lambda: {'detected': bool(hermes.find_hermes()), 'providers': hermes_providers(a), 'profiles': hermes.discover_profiles(root), 'aux': hermes.discover_aux(root)}
    apply = lambda res, profiles, dry_run, progress=None: hermes.apply_selection(res, profiles, a.hermes_home, None, dry_run, progress=progress)
    api = server.Api(store.merged_data, info, store.pick_providers, weights_file(a), _resources.files('hermes_roster').joinpath('roster.html').read_bytes(), apply, lambda doc: web_remove(doc, a.hermes_home), lambda names: web_refresh(a, names), lambda: web_refresh_scores(a), lambda action: autopilot_daemon(action, a), scores_key=scores_ready, key_save=web_scores_key)
    if autopilot.read(autopilot.state_path(weights_file(a)))['enabled']: start_autopilot(a, quiet=True)  # no-op under the unit
    server.serve(api, a.port, a.host, a.lan)
    return 0


def refresh_provider(a, provider):
    """Rebuilds data-<provider>.json from the provider catalog (API or --catalog-file) and the LLM-Stats scores."""
    p = catalog.PROVIDERS[provider]
    if a.catalog_file: cat = json.loads(Path(a.catalog_file).read_text(encoding='utf-8'))
    else:
        key = p.key_env and os.environ.get(p.key_env)
        print(f"GET {p.url} " + ('with key' if key else f"without key ({p.key_env} not set)" if p.key_env else 'without key'))
        cat = catalog.fetch(provider, key)
    d = catalog.build(provider, cat, Path(a.scores).read_text(encoding='utf-8'))
    d['fetched_at'] = time.strftime('%Y-%m-%d')
    out = store.data_path(provider, a.out)
    out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{out}: {d['n_scored']} models scored out of {d['n_nous']} entries ({', '.join(f'{k} {v}' for k, v in d['log'].items())})")


def scores_extra_names():
    """Names of the models the provider catalogs serve, taken from the `unrated` lists of the data files: the API's own list drives the refresh, these are only reported when LLM Stats does not know them."""
    names = []
    for f in sorted(store.data_dir().glob('data-*.json')):
        try: names += [u['name'] for u in json.loads(f.read_text(encoding='utf-8')).get('unrated') or []]
        except (OSError, ValueError): continue
    return names


def repo_slug(root, run=subprocess.run):
    """`owner/repo` of the GitHub remote of `root`, None when there is none."""
    try:
        url = run(['git', '-C', str(root), 'remote', 'get-url', 'origin'], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    m = re.search(r'github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$', url)
    return f'{m.group(1)}/{m.group(2)}' if m else None


def github_token(run=subprocess.run, env_file=None):
    """The GitHub token, from the environment, `gh`, or the Hermes environment file the machine already holds."""
    for k in ('GITHUB_TOKEN', 'GH_TOKEN'):
        if os.environ.get(k): return os.environ[k]
    try:
        r = run(['gh', 'auth', 'token'], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip(): return r.stdout.strip()
    except OSError:
        pass
    f = Path(env_file) if env_file else Path.home()/'.hermes'/'.env'
    try:
        for line in f.read_text(encoding='utf-8').splitlines():
            if line.startswith(('GITHUB_TOKEN=', 'GH_TOKEN=')) and '=' in line:
                v = line.split('=', 1)[1].strip().strip('"\'')
                if v: return v
    except OSError:
        pass
    return None


class _KeepAuthOffRedirect(urllib.request.HTTPRedirectHandler):
    """The artifact zip redirects to a signed storage URL that carries its own credentials: forwarding ours makes the storage refuse it."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r is not None and urllib.parse.urlparse(newurl).netloc != urllib.parse.urlparse(req.full_url).netloc:
            r.remove_header('Authorization')
        return r


def scores_from_artifact(root, dest, token=None, open_url=None):
    """Replaces the scores file with the newest generation of the refresh workflow, read from its run artifact instead of the commit: a run whose push lost the race still serves its data, and the working tree is not touched. Never raises, never blocks the refresh."""
    def get(url):
        if open_url: return open_url(url)
        h = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'roster'}
        if token: h['Authorization'] = f'Bearer {token}'
        opener = urllib.request.build_opener(_KeepAuthOffRedirect)
        with opener.open(urllib.request.Request(url, headers=h), timeout=20) as r: return r.read()

    def api(url): return json.loads(get(url))
    try:
        slug = repo_slug(root)
        if not slug: return 'scores: no GitHub remote, using the local file'
        runs = api(f'https://api.github.com/repos/{slug}/actions/workflows/refresh-scores.yml/runs?per_page=10&status=completed')
        run = next((r for r in runs.get('workflow_runs') or [] if r.get('conclusion') == 'success'), None)
        if not run: return 'scores: no successful refresh run, using the local file'
        arts = api(f"https://api.github.com/repos/{slug}/actions/runs/{run['id']}/artifacts")
        art = next((a for a in arts.get('artifacts') or [] if str(a.get('name', '')).startswith('llmstats-') and not a.get('expired')), None)
        if not art: return f"scores: run {run['id']} has no artifact, using the local file"
        dest = Path(dest)
        if dest.is_file() and dest.stat().st_mtime >= calendar.timegm(time.strptime(run['created_at'], '%Y-%m-%dT%H:%M:%SZ')):
            return 'scores: the local file is newer than the last run, kept'
        with zipfile.ZipFile(io.BytesIO(get(f"https://api.github.com/repos/{slug}/actions/artifacts/{art['id']}/zip"))) as z:
            data = json.loads(z.read(next(n for n in z.namelist() if n.endswith('.json'))))
        if not data.get('models'): return 'scores: the artifact holds no model, using the local file'
        if dest.is_file(): dest.with_name(dest.name + '.bak').write_bytes(dest.read_bytes())
        dest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return f"scores: {len(data['models'])} models from run {run['id']}, artifact {art['name']}"
    except Exception as e:
        return f'scores: artifact unavailable, using the local file ({e})'


def cmd_refresh_scores(a):
    """Rewrites the scores file from the LLM Stats API (key in LLMSTATS_API_KEY, e.g. in the .env file), covering the models of the data files too, not only the ones already scored, and reading again only the models older than --max-age days, or every one of them with --all; the previous file is kept as `<file>.bak`. Run `refresh` afterwards to rebuild the data. Exit code 1 on failure."""
    f = Path(a.scores)
    if getattr(a, 'fetch', False): print(scores_from_artifact(store.env_file().parent, f, github_token()))
    extra = scores_extra_names()
    try: text, log = llmstats.refresh_scores(os.environ.get('LLMSTATS_API_KEY'), f.read_text(encoding='utf-8') if f.is_file() else '', extra_names=extra, max_age=0 if a.all else a.max_age)
    except RuntimeError as e: print(f'error: {e}', file=sys.stderr); return 1
    if f.is_file(): f.replace(f.with_name(f.name + '.bak'))
    f.write_text(text, encoding='utf-8')
    print(f'{f}: {log}')
    return 0


def cmd_refresh(a):
    """Refreshes the given providers; without --providers, those the Hermes config uses, else every known provider. A failing provider does not stop the others; exit code 1 if any failed."""
    wanted = list(catalog.PROVIDERS) if 'all' in (a.providers or []) else a.providers
    if len(wanted or []) != 1 and (a.catalog_file or a.out):
        print('--catalog-file and --out need exactly one provider in --providers', file=sys.stderr); return 2
    if not Path(a.scores).is_file(): print(scores_from_artifact(store.env_file().parent, Path(a.scores), github_token()))
    if not Path(a.scores).is_file():
        print(f'scores file not found: {a.scores} (run refresh-scores, or give the file with --scores; see docs/user/cli.md)', file=sys.stderr); return 3
    failed = []
    new_refresh()
    for provider in (wanted or hermes_providers(a) or list(catalog.PROVIDERS)):
        try: refresh_provider(a, provider)
        except Exception as e: failed.append(provider); print(f'{provider}: refresh failed: {e}', file=sys.stderr)
    return 1 if failed else 0

def cmd_profiles(a):
    root = hermes.hermes_root(a.hermes_home)
    found = hermes.discover_profiles(root)
    if not found: print('no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    txt = json.dumps({'version': 1, 'hermes_profiles': found, 'hermes_aux': hermes.discover_aux(root)}, indent=2, ensure_ascii=False)
    if a.out: Path(a.out).write_text(txt, encoding='utf-8'); print(f'{len(found)} profile(s) -> {a.out}')
    else: print(txt)
    return 0


def cmd_update(a, run=hermes.run_quiet):
    root = hermes.hermes_root(a.hermes_home)
    found = hermes.discover_profiles(root)
    if a.all and not found: print('--all: no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    if a.all: a.profile = [p['name'] for p in found]
    cfg, res = load(a, [p['name'] for p in found] + a.profile, hermes.discover_aux(root))
    if found: cfg['hermes_profiles'] = found
    live = Path(a.live_file)
    live.write_text(json.dumps({'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'config': cfg, 'selection': res}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'live: {live} ({len(res["customized"])} customized entity(ies), gap {res["delta"]:g})')
    if not a.apply: return 0
    try: r = hermes.apply_selection(res, a.profile, a.hermes_home, a.hermes, a.dry_run, run, backup_keep=a.backup_keep, backup_max_age=a.backup_max_age)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print(f'hermes: {r["hermes"]}\nprofiles: {", ".join(a.profile)} · {len(r["rows"])} settings' + (' · dry-run' if a.dry_run else ''))
    for x in r['rows']:
        print(f'  [{x["profile"]}] {x["key"]}: ' + (f'{x["value"]} (unchanged)' if not x['changed'] else f'{x["old"] if x["old"] is not None else "(missing)"} -> {x["value"]}'))
    print(f'{r["changed"]} change(s) out of {len(r["rows"])}')
    if r['applied']:
        store.atomic_json(store.snapshot_path(weights_file(a)), cfg)
        print('permanent: written to Hermes.')
    return 0


def cmd_remove(a):
    root = hermes.hermes_root(a.hermes_home)
    if not root: print('no Hermes root found (--hermes-home?)', file=sys.stderr); return 3
    try: done, lines = hermes.remove_entries(root, a.type, a.name, None if a.all else (a.profile or ['default']), a.backup_keep, a.backup_max_age)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print('\n'.join(lines))
    print(f'{done} profile(s) updated')
    return 0 if done else 1


def cmd_backups(a):
    root = hermes.hermes_root(a.hermes_home)
    entries = hermes.list_backups(a.profile) if a.profile else hermes.list_backups_all()
    if not entries:
        print('no backups'); return 0
    current = None
    for prof, path, ts, size in entries:
        if prof != current:
            current = prof
            cfg = hermes.config_file(root, prof) if root else '-'
            print(f'{prof} ({cfg}):')
        print(f'  {ts}  {size:>7}  {path}')
    return 0


def cmd_restore(a):
    root = hermes.hermes_root(a.hermes_home)
    if not root: print('no Hermes root found (--hermes-home?)', file=sys.stderr); return 3
    try: config, src, prev = hermes.restore_backup(root, a.profile, a.backup, a.backup_keep, a.backup_max_age, a.dry_run)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print(f'{"would restore" if a.dry_run else "restored"} {a.profile}: {src} -> {config}' + (f' (previous config backed up: {prev})' if prev else ''))
    return 0


def cmd_revert(a):
    """Puts the weights of the given profiles and slots, and the given staff keys, in the weights file back to the values saved by the last write to Hermes (see `store.snapshot_path`). An entity missing from that snapshot returns to its default. With no --profile, no --slot and no --key, every profile, slot and key is reverted. Exit code 3 when nothing was ever saved."""
    w = weights_file(a); snap = store.snapshot_path(w)
    if not snap.is_file(): print(f'nothing saved yet ({snap.name} missing): write to Hermes first', file=sys.stderr); return 3
    cur = json.loads(w.read_text(encoding='utf-8')) if w.is_file() else {'version': 2}
    old = json.loads(snap.read_text(encoding='utf-8'))
    everything = not (a.profile or a.slot or a.key)
    for sect, ids in (('profiles', a.profile or []), ('aux', a.slot or [])):
        if everything: ids = sorted(set(cur.get(sect, {})) | set(old.get(sect, {})))
        elif ids and sect not in cur and sect == 'aux': print('the weights file has no aux section: slots keep their defaults', file=sys.stderr); continue
        for i in ids:
            if i in old.get(sect, {}): cur.setdefault(sect, {})[i] = old[sect][i]
            else: cur.get(sect, {}).pop(i, None)
    keys = a.key or []
    if everything: keys = sorted(set(cur.get('staff', {})) | set(old.get('staff', {})))
    for k in keys:
        if k in old.get('staff', {}): cur.setdefault('staff', {})[k] = old['staff'][k]
        elif cur.get('staff'): cur['staff'].pop(k, None)
    store.atomic_json(w, cur)
    print(f'{w}: reverted {"everything" if everything else ", ".join((a.profile or []) + (a.slot or []) + (a.key or []))} to the weights of the last write to Hermes')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('select', 'update'):
        s = sub.add_parser(name)
        s.add_argument('--weights', help='weights file (default: <data>/roster-weights.json)')
        s.add_argument('--data', help='data file (default: <data>/data-<provider>.json)')
        s.add_argument('--providers', type=provider_list, help='comma-separated models providers, or "all" (those with a data file): all given providers are candidates (default: providers of the weights file, else those of the Hermes config that have data, else nous)')
        s.add_argument('--free-only', type=provider_list, help='comma-separated providers reduced to their free models in the analysis (overrides the file value; default: none)')
        s.add_argument('--delta', type=float, help='minimum gap between aliases (overrides the file value)')
        s.add_argument('--axis', action='append', metavar='NAME=VALUE', help='set one weight for this run, without touching any file (repeatable): reasoning, preference, coding, agents, vision, longctx, domains, economy')
        s.add_argument('--set', action='append', metavar='KEY', help='elect one staff key for this run, without touching any file (repeatable): 1 to 5 dot-separated segments [a-z0-9][a-z0-9_-]*, written as <key>.model and .provider at the root of config.yaml (the key model writes model.default, the key cron writes cron.model and cron.model_provider)')
        if name == 'select': s.add_argument('--format', choices=('json', 'hermes'), default='json')
        else:
            s.add_argument('--live-file', default=str(store.data_dir()/'live.json'))
            s.add_argument('--apply', action='store_true', help='permanent save into Hermes (if the CLI is detected)')
            s.add_argument('--dry-run', action='store_true', help='with --apply: print without writing to Hermes')
            s.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
            s.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
            s.add_argument('--profile', action='append', help='target Hermes profile (repeatable, default: default)')
            s.add_argument('--all', action='store_true', help='all profiles at once')
            s.add_argument('--hermes', help='path to the hermes CLI')
            s.add_argument('--hermes-home', help='Hermes root (default: detected)')
    rf = sub.add_parser('refresh', help='rebuild the catalog of the given providers, by default those the Hermes config uses')
    rf.add_argument('--providers', type=provider_list, help='comma-separated providers to refresh, or "all" (default: providers found in the Hermes config, else all)')
    rf.add_argument('--hermes-home', help='Hermes root to read the providers from (default: detected)')
    rf.add_argument('--scores', default=str(store.data_dir()/'llmstats.json'), help='LLM Stats scores file (<data>/llmstats.json; the older name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health text is read too)')
    rf.add_argument('--catalog-file', help='already downloaded catalog JSON (else GET; key in NOUS_API_KEY / OPENROUTER_API_KEY); requires one provider')
    rf.add_argument('--out', help='output file (default: <data>/data-<provider>.json); requires one provider')
    rs = sub.add_parser('refresh-scores', help='rewrite the LLM Stats scores file from the LLM Stats API (key LLMSTATS_API_KEY, e.g. in .env), then run `refresh`')
    rs.add_argument('--scores', default=str(store.data_dir()/'llmstats.json'), help='scores file to rewrite (the previous one is kept as .bak)')
    rs.add_argument('--max-age', type=int, default=3, metavar='DAYS', help='read a model again only when it was read more than DAYS ago (default: 3), which keeps the run inside the plan quota; a model never read is always read, so a new one is picked up on the next run')
    rs.add_argument('--all', action='store_true', help='read every model whatever its age, as if --max-age 0: one call per model the API knows, trimmed by the quota left today')
    rs.add_argument('--fetch', dest='fetch', action='store_true', help='read the last generation published by a refresh workflow before calling the API (an installation that uploads its scores as run artifacts; off by default, this repository runs no workflow)')
    sv = sub.add_parser('serve', help='serve the web page and its compute API locally')
    sv.add_argument('--port', type=int, default=8765)
    sv.add_argument('--weights', help='weights file read at startup and updated by the page (default: <data>/roster-weights.json)')
    sv.add_argument('--hermes-home', help='Hermes root (default: detected)')
    sv.add_argument('--background', action='store_true', help='run detached (log in data/serve.log) instead of blocking; stop it with `stop`')
    sv.add_argument('--host', default='127.0.0.1', help='interface to bind (default: 127.0.0.1)')
    sv.add_argument('--lan', action='store_true', help='listen on all interfaces (unauthenticated: the bind is the exposure control)')
    sub.add_parser('stop', help='stop the server started with `serve --background`')
    au = sub.add_parser('autopilot', help='run the autopilot (rebuild the data and write the saved plan on a period), with or without `serve`')
    au.add_argument('--weights', help='weights file whose plan is written (default: <data>/roster-weights.json)')
    au.add_argument('--hermes-home', help='Hermes root (default: detected)')
    au.add_argument('--every', type=int, default=5, help='seconds between two checks of the period (default: 5)')
    au.add_argument('--minutes', type=int, help='period between two passes, in minutes (15 to 1440; default: the saved period)')
    au.add_argument('--profiles', help='comma-separated Hermes profiles written at each pass (default: the saved list)')
    au.add_argument('--scores-every', type=float, dest='scores_every', help='hours between two refreshes of the LLM Stats scores (0 to never; default: the saved value, 24 on a new plan)')
    au.add_argument('--background', action='store_true', help='start detached instead of blocking (log in data/autopilot.log)')
    au.add_argument('--status', action='store_true', help='print the state of the autopilot and exit')
    au.add_argument('--stop', action='store_true', help='stop the running autopilot daemon')
    au.add_argument('--install', action='store_true', help='install and start a systemd user unit, so the autopilot survives a reboot without `serve`')
    au.add_argument('--uninstall', action='store_true', help='remove that unit')
    rv = sub.add_parser('revert', help='put weights back to those of the last write to Hermes (all profiles and slots unless --profile/--slot is given)')
    rv.add_argument('--weights', help='weights file (default: <data>/roster-weights.json)')
    rv.add_argument('--hermes-home', help='Hermes root (default: detected)')
    rv.add_argument('--profile', action='append', help='profile to revert (repeatable)')
    rv.add_argument('--slot', action='append', help='auxiliary slot to revert (repeatable)')
    rv.add_argument('--key', action='append', help='staff key to revert (repeatable, e.g. team.review)')
    rm = sub.add_parser('remove', help='remove an alias, an auxiliary slot or a staff key from the Hermes configs (with backup)')
    rm.add_argument('type', choices=['alias', 'aux', 'staff'])
    rm.add_argument('name')
    rm.add_argument('--profile', action='append')
    rm.add_argument('--all', action='store_true')
    rm.add_argument('--hermes-home')
    rm.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
    rm.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
    br = sub.add_parser('backups', help='list the config.yaml backups (in the data folder)')
    br.add_argument('--profile')
    br.add_argument('--hermes-home')
    rs = sub.add_parser('restore', help='restore a config.yaml from a backup')
    rs.add_argument('profile', nargs='?', default='default')
    rs.add_argument('--backup', required=True, help='index from `roster backups`, a backup filename, or a full path')
    rs.add_argument('--hermes-home')
    rs.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
    rs.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
    rs.add_argument('--dry-run', action='store_true', help='print what would be restored without writing')
    pr = sub.add_parser('profiles'); pr.add_argument('--hermes-home'); pr.add_argument('--out', help='write this JSON file (to import into the page)')
    a = ap.parse_args(argv)
    store.ensure_layout(hermes_root=hermes.hermes_root(getattr(a, 'hermes_home', None)))
    store.load_env(store.env_file())
    if a.cmd == 'update': a.profile = a.profile or ['default']
    try:
        return {'select': cmd_select, 'update': cmd_update, 'profiles': cmd_profiles, 'remove': cmd_remove, 'backups': cmd_backups, 'restore': cmd_restore, 'refresh': cmd_refresh, 'refresh-scores': cmd_refresh_scores, 'serve': cmd_serve, 'stop': cmd_stop, 'autopilot': cmd_autopilot, 'revert': cmd_revert}[a.cmd](a)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'error: {e}', file=sys.stderr); return 1

if __name__ == '__main__':
    sys.exit(main())