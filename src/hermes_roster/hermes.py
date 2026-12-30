"""Everything that touches a Hermes installation: detection, profiles, reading and writing config.yaml.

Writing goes straight into each config.yaml with ruamel.yaml (round trip, atomic, verified by re-parsing). When ruamel.yaml is not installed, or a setting cannot be written that way, the fallback is one `hermes config set` per setting. Reading the current values also needs ruamel.yaml: without it every setting counts as changed.

`web_extract` is skipped: it is no longer an auxiliary LLM in Hermes (hermes_cli/config_defaults.py).
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import catalog, store
from .engine import check_staff_key

SKIP_SLOTS = {'web_extract'}


class ApplyError(RuntimeError):
    """Writing to Hermes could not start or failed; `code` is the CLI exit code."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def run_quiet(cmd, **kw):
    """subprocess.run that never opens a console window on Windows: a background server has no console, so every hermes.exe call would otherwise pop one."""
    if os.name == 'nt': kw['creationflags'] = kw.get('creationflags', 0) | subprocess.CREATE_NO_WINDOW
    return subprocess.run(cmd, **kw)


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
    homes = [Path(h).expanduser() for h in (explicit, os.environ.get('HERMES_HOME'),
             os.environ.get('LOCALAPPDATA') and Path(os.environ['LOCALAPPDATA'])/'hermes', Path.home()/'.hermes') if h]
    return next((h for h in homes if (h/'config.yaml').is_file()), next((h for h in homes if h.is_dir()), None))


def hermes_provider(r):
    return catalog.PROVIDERS[r['src']].hermes


def configured_providers(root):
    """Hermes provider names used as `provider:` values in the config.yaml of the root and of its profiles, in file order (`auto` and `custom` ignored). Read-only."""
    files = [Path(root)/'config.yaml'] + sorted((Path(root)/'profiles').glob('*/config.yaml')) if root else []
    out = []
    for f in files:
        for m in re.finditer(r'^\s*(?:-\s+)?provider:\s*[\'"]?([A-Za-z0-9_.:-]+)', f.read_text(encoding='utf-8', errors='replace') if f.is_file() else '', re.M):
            if m.group(1) not in ('auto', 'custom') and m.group(1) not in out: out.append(m.group(1))
    return out


def config_file(root, profile):
    return (root if profile == 'default' else root/'profiles'/profile)/'config.yaml'


def describe(d):
    """Profile description: `description:` from profile.yaml, else the first paragraph of SOUL.md (200 chars max)."""
    y = d/'profile.yaml'
    if y.is_file():
        m = re.search(r'^description:[ \t]*(.*(?:\n[ \t]+\S.*)*)', y.read_text(encoding='utf-8', errors='replace'), re.M)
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


def chain(r):
    """JSON value of fallback_chain (a list read as YAML by `hermes config set`): the same model at other providers first, then the fallback model."""
    return json.dumps([{'provider': catalog.PROVIDERS[c['src']].hermes, 'model': c['id']} for c in r['chain']])


def plan(res, profiles):
    """[(profile, key, value)]: the profile's model_aliases (res['aliases'], in config order) + auxiliary slots + staff mother keys. A staff key X writes `X.model` (the key `model` alone writes `model.default`) and `X.provider`; the key `cron` writes the top-level `cron.model` and `cron.model_provider` instead. Aliases removed from the config are not deleted from Hermes."""
    out = []
    for p in profiles:
        if p not in res['profiles']: raise ValueError(f'unknown profile: {p}')
        for tier in res['aliases']:
            r = res['profiles'][p].get(tier)
            if r: out += [(p, f'model_aliases.{tier}.model', r['id']), (p, f'model_aliases.{tier}.provider', hermes_provider(r))]
        for slot, r in res['auxiliary'].items():
            if r and slot not in SKIP_SLOTS:
                out += [(p, f'auxiliary.{slot}.model', r['id']), (p, f'auxiliary.{slot}.provider', hermes_provider(r))]
                if r.get('chain'): out.append((p, f'auxiliary.{slot}.fallback_chain', chain(r)))
        for key, r in (res.get('staff') or {}).items():
            if r:
                if key == 'cron': out += [(p, 'cron.model', r['id']), (p, 'cron.model_provider', hermes_provider(r))]
                else: out += [(p, f"{key}.{'default' if key == 'model' else 'model'}", r['id']), (p, f'{key}.provider', hermes_provider(r))]
    return out


def same(old, value):
    """True when the current value `old` equals the planned `value` (a string: JSON for lists)."""
    if old is None: return False
    if isinstance(old, str): return old == value
    try: return old == json.loads(value)
    except ValueError: return False


def hcmd(exe, profile, *args):
    return [exe] + (['-p', profile] if profile != 'default' else []) + ['config', *args]


def yaml_rt():
    """A fresh ruamel round-trip parser (one per thread); ImportError when ruamel.yaml is not installed."""
    import ruamel.yaml
    return ruamel.yaml.YAML(typ='rt')


def yaml_get(data, key):
    node = data
    for seg in key.split('.'):
        if not isinstance(node, dict) or seg not in node: return None
        node = node[seg]
    return node


def yaml_set(data, key, value):
    """Sets a dotted key, creating intermediate mappings. False when the path crosses something that is not a mapping."""
    segs = key.split('.')
    node = data
    for seg in segs[:-1]:
        if seg not in node: node[seg] = {}
        if not isinstance(node[seg], dict): return False
        node = node[seg]
    node[segs[-1]] = value
    return True


BACKUP_RE = re.compile(r'\.roster\.bak-(\d{8}T\d{12}Z)(?:-\d+)?$')


def prune_backups(directory, keep, max_age_days, protect=None):
    """Remove old backups of one config, newest first: at most `keep` (0 = unlimited) and younger than `max_age_days` days (0 = no limit). `protect` is never removed. Returns the removed paths."""
    entries = []
    for p in Path(directory).glob('*.roster.bak-*'):
        m = BACKUP_RE.search(p.name)
        if not m: continue
        try: ts = datetime.strptime(m.group(1), '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
        except ValueError: continue
        entries.append((ts, p))
    if not entries: return []
    cutoff = None if max_age_days == 0 else datetime.now(timezone.utc) - timedelta(days=max_age_days)
    kept = {protect} if protect is not None else set()
    candidates = [(ts, p) for ts, p in entries if p != protect and (cutoff is None or ts >= cutoff)]
    candidates.sort(key=lambda x: (x[0], x[1].name), reverse=True)
    if keep != 0: candidates = candidates[:max(keep - 1, 0)]
    kept.update(p for _, p in candidates)
    removed = [p for _, p in entries if p not in kept]
    for p in removed:
        try: p.unlink()
        except OSError: pass
    return removed


def backup(path, profile=None, keep=None, max_age_days=None, dest=None):
    """Copy `path` into the data folder and prune the older backups of that config.

    Layout: `<data>/backups/config.yaml.roster.bak-<UTC ts>` for the root profile
    (profile None), `<data>/backups/profiles/<profile>/config.yaml.roster.bak-<UTC ts>`
    otherwise. `keep` (0 = unlimited) and `max_age_days` (0 = no limit) come from the
    arguments or ROSTER_BACKUP_KEEP / ROSTER_BACKUP_MAX_AGE. Returns the backup path.
    """
    path = Path(path)
    keep, max_age = store.backup_policy(keep, max_age_days)
    root = Path(dest) if dest else store.backup_dir()
    target = root if profile is None else root/'profiles'/profile
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    bak = target / f'{path.name}.roster.bak-{stamp}'
    n = 0
    while bak.exists():
        n += 1
        bak = target / f'{path.name}.roster.bak-{stamp}-{n}'
    shutil.copyfile(path, bak)
    os.chmod(bak, 0o600)
    removed = prune_backups(target, keep=keep, max_age_days=max_age, protect=bak)
    if removed: print(f'pruned: {len(removed)} old backup(s) in {target}')
    return bak


def list_backups(profile=None):
    """Backups of one config (or all), newest first: [(profile, path, timestamp, size)]. `profile` 'default'/None is the root config."""
    root = store.backup_dir()
    targets = [(None, root)] if profile in (None, 'default') else [(profile, root/'profiles'/profile)]
    out = []
    for prof, d in targets:
        for p in sorted(d.glob('config.yaml.roster.bak-*'), key=lambda p: p.name, reverse=True):
            m = BACKUP_RE.search(p.name)
            if not m: continue
            out.append((prof or 'default', p, m.group(1), p.stat().st_size))
    return out


def list_backups_all():
    """Every config's backups, root first then each profile folder, each newest first."""
    root = store.backup_dir()
    out = list_backups('default')
    profiles = root/'profiles'
    if profiles.is_dir():
        for d in sorted(p for p in profiles.iterdir() if p.is_dir()):
            out.extend(list_backups(d.name))
    return out


def restore_backup(root, profile, selector, backup_keep=None, backup_max_age=None, dry_run=False):
    """Restore `config.yaml` of one profile from a backup. `selector` is a 1-based index from `list_backups`, a backup filename, or a full path inside that profile's backup folder.

    The current config is backed up first (same retention policy), the backup must read as YAML, and the replacement is atomic. Returns (config, backup, previous_backup); with dry_run nothing is written. Raises ApplyError when the selector is unknown, ambiguous, outside the profile's folder, or the backup does not read as YAML.
    """
    profile = profile or 'default'
    entries = list_backups(profile)
    if not entries: raise ApplyError(f'no backup for profile {profile}', 7)
    if selector.isdigit():
        idx = int(selector)
        if not 1 <= idx <= len(entries): raise ApplyError(f'backup index {idx} out of 1..{len(entries)}', 7)
        src = entries[idx-1][1]
    else:
        cand = Path(selector).expanduser()
        if cand.is_file(): src = cand
        else:
            matches = [p for _, p, _, _ in entries if p.name == selector or p.name.endswith('/' + selector)]
            if len(matches) != 1: raise ApplyError(f'backup not found or ambiguous: {selector}', 7)
            src = matches[0]
    expected = store.backup_dir() if profile == 'default' else store.backup_dir()/'profiles'/profile
    if src.parent != expected or not src.name.startswith('config.yaml.roster.bak-'):
        raise ApplyError(f'backup not in the profile folder: {src}', 7)
    try:
        yaml_rt().load(src.read_text(encoding='utf-8'))
    except Exception as e:
        raise ApplyError(f'the backup does not read as YAML: {e}', 7)
    config = config_file(root, profile)
    prev = None
    if config.is_file() and not dry_run:
        prev = backup(config, None if profile == 'default' else profile, backup_keep, backup_max_age)
    if dry_run: return config, src, prev
    tmp = config.with_name(config.name + '.restore-tmp')
    tmp.write_bytes(src.read_bytes())
    os.replace(tmp, config)
    try:
        yaml_rt().load(config.read_text(encoding='utf-8'))
    except Exception as e:
        if prev is not None: shutil.copyfile(prev, config)
        raise ApplyError(f'the restored config does not read back: {e}', 7)
    return config, src, prev


def write_yaml(path, y, data, expect=()):
    """Dumps `data` to `path` atomically. The text is parsed back first and every (key, value) of `expect` must read back identical; returns False, writing nothing, when one does not."""
    buf = io.StringIO()
    y.dump(data, buf)
    text = buf.getvalue()
    check = y.load(text) or {}
    if any(yaml_get(check, k) != v for k, v in expect): return False
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)
    return True


def read_current(spec):
    """{profile: {dotted key: value}} read from the profiles' config.yaml; `spec` is {profile: (path, keys)}. Empty without ruamel.yaml; an unreadable file reads as empty."""
    try: y = yaml_rt()
    except ImportError: return {}
    out = {}
    for p, (path, keys) in spec.items():
        try: data = y.load(path.read_text(encoding='utf-8')) or {}
        except Exception: data = {}
        out[p] = {k: v for k in keys for v in [yaml_get(data, k)] if v is not None}
    return out


def apply_direct(path, steps):
    """Writes (profile, key, value) steps straight into a config.yaml, verified by re-parsing. None on success, else the reason it cannot be done this way (the caller falls back to the CLI)."""
    try:
        y = yaml_rt()
        norm = []
        for _, key, val in steps:
            if isinstance(val, str):
                try: parsed = json.loads(val)
                except ValueError: parsed = None
                if isinstance(parsed, (list, dict)): val = parsed
            norm.append((key, val))
        data = y.load(path.read_text(encoding='utf-8')) or {}
        if not all(yaml_set(data, k, v) for k, v in norm): return 'a path crosses a non-mapping value'
        return None if write_yaml(path, y, data, norm) else 'the written file did not read back identical'
    except ImportError: return 'ruamel.yaml is not installed'
    except Exception as e: return f'{type(e).__name__}: {e}'


def cli_path(exe, profile, run, env):
    """Path of a profile's config.yaml according to `hermes -p <profile> config path`, or None."""
    r = run(hcmd(exe, profile, 'path'), capture_output=True, text=True, env=env)
    lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
    return Path(lines[-1]) if lines and Path(lines[-1]).is_file() else None


def apply_to_hermes(exe, steps, paths, run=run_quiet, env=None, progress=None, backup_keep=None, backup_max_age=None):
    """Backs up each profile's config.yaml into the data folder, then writes its settings.

    `paths` is {profile: config.yaml path}. Each profile is written directly (`apply_direct`); when that is not possible it falls back to one `hermes config set` per setting. Profiles run in parallel (one file each: two writers on the same file would lose updates). Returns [{profile, path, backup}]; raises ApplyError. `progress(done, total)` is called as settings are written. Backups go to `<data>/backups` (or `<data>/backups/profiles/<profile>`), pruned to the policy (`--backup-keep`, `--backup-max-age`, else ROSTER_BACKUP_KEEP / ROSTER_BACKUP_MAX_AGE).
    """
    files = [{'profile': p, 'path': str(f), 'backup': str(backup(f, None if p == 'default' else p, backup_keep, backup_max_age))} for p, f in paths.items()]
    for f in files: print(f"backup: {f['backup']}")
    lock, done = threading.Lock(), [0]

    def tick(n):
        with lock:
            done[0] += n
            if progress: progress(done[0], len(steps))

    def write(profile):
        mine = [x for x in steps if x[0] == profile]
        why = apply_direct(paths[profile], mine)
        if why is None: return tick(len(mine))
        print(f'{profile}: direct write not possible ({why}), using hermes config set', file=sys.stderr)
        for p, key, val in mine:
            r = run(hcmd(exe, p, 'set', key, val if isinstance(val, str) else json.dumps(val)), capture_output=True, text=True, env=env)
            if r.returncode: raise ApplyError(f'failed [{p}] {key}: {(r.stderr or r.stdout).strip()[-300:]}', 5)
            tick(1)

    with ThreadPoolExecutor(max_workers=max(len(paths), 1)) as pool:
        for f in [pool.submit(write, p) for p in paths]: f.result()
    return files


def apply_selection(res, profiles, hermes_home=None, hermes=None, dry_run=True, run=run_quiet, progress=None, backup_keep=None, backup_max_age=None):
    """Compares the selection `res` with the profiles' config.yaml and, unless dry_run, writes it.

    Only the settings that differ are written, and only profiles with a difference are backed up.

    Returns {'hermes', 'rows': [{profile, key, value, old, changed}], 'changed', 'applied', 'files': [{profile, path, backup, changes}]} (files only for the profiles written). Raises ApplyError when the hermes CLI is missing, a config is not found or a write fails, ValueError for an unknown profile.
    """
    exe = find_hermes(hermes)
    if not exe: raise ApplyError('hermes CLI not found (PATH, --hermes, HERMES_BIN, HERMES_HOME/bin): nothing written to Hermes.', 3)
    steps = plan(res, profiles)
    root = hermes_root(hermes_home)
    known = {p: config_file(root, p) for p in profiles if root and config_file(root, p).is_file()}
    cur = read_current({p: (f, [k for q, k, _ in steps if q == p]) for p, f in known.items()})
    rows = [{'profile': p, 'key': k, 'value': v, 'old': None if o is None else (o if isinstance(o, str) else json.dumps(o, default=str)), 'changed': not same(o, v)}
            for p, k, v in steps for o in [cur.get(p, {}).get(k)]]
    todo = [(r['profile'], r['key'], r['value']) for r in rows if r['changed']]
    files = []
    if not dry_run and todo:
        env = {**os.environ, 'HERMES_HOME': str(root)} if hermes_home and root else None
        targets = [p for p in profiles if any(t[0] == p for t in todo)]
        paths = {p: known.get(p) or cli_path(exe, p, run, env) for p in targets}
        missing = [p for p, f in paths.items() if not f]
        if missing: raise ApplyError(f'config not found for {missing[0]}: aborting, nothing written.', 4)
        if progress: progress(0, len(todo))
        files = [{**f, 'changes': sum(r['changed'] for r in rows if r['profile'] == f['profile'])} for f in apply_to_hermes(exe, todo, paths, run, env, progress, backup_keep, backup_max_age)]
    return {'hermes': exe, 'rows': rows, 'changed': len(todo), 'applied': not dry_run, 'files': files}


def _staff_key_exists(root, profile, name):
    """True when `name` is in that profile's config.yaml: nested at the root, flat under its full dotted name, or still in a legacy `staff` section."""
    path = config_file(root, profile)
    if not path.is_file(): return False
    try:
        y = yaml_rt(); data = y.load(path.read_text(encoding='utf-8')) or {}
    except Exception: return False
    if not isinstance(data, dict): return False
    for base in (data, data.get('staff')):
        if not isinstance(base, dict): continue
        node, ok = base, True
        for seg in name.split('.'):
            if not isinstance(node, dict) or seg not in node: ok = False; break
            node = node[seg]
        if ok or name in base: return True
    return False


def remove_entries(root, kind, name, profiles=None, backup_keep=None, backup_max_age=None):
    """Removes `model_aliases.<name>` (kind 'alias'), `auxiliary.<name>` (kind 'aux') or the dotted key `<name>` (kind 'staff', a mother key at the root of config.yaml: the subtree goes, then every parent left empty; the key `model` removes `model.default` and `model.provider` only) from the given profiles' config.yaml (all detected ones when none are given), each with a backup in the data folder. The staff key `cron` removes the top-level `cron.model` and `cron.model_provider` instead, leaving the other cron settings in place. A key kept flat under its full dotted name, or still nested in a legacy `staff` section, is removed as-is. Returns (count of profiles changed, report lines). Needs ruamel.yaml: ApplyError otherwise. Backups follow the retention policy (`--backup-keep`, `--backup-max-age`, else ROSTER_BACKUP_KEEP / ROSTER_BACKUP_MAX_AGE)."""
    if kind == 'staff':
        try: check_staff_key(name)
        except ValueError:
            targets = profiles or [x['name'] for x in discover_profiles(root)]
            if not any(_staff_key_exists(root, p, name) for p in targets): raise
    section = 'model_aliases' if kind == 'alias' else 'auxiliary' if kind == 'aux' else 'staff'
    try: yaml_rt()
    except ImportError: raise ApplyError('removing an entry needs ruamel.yaml (pip install ruamel.yaml)', 6)
    done, lines = 0, []
    for p in profiles or [x['name'] for x in discover_profiles(root)]:
        path = config_file(root, p)
        if not path.is_file(): lines.append(f'  [{p}] no config'); continue
        label = None if p == 'default' else p
        def bk(): return backup(path, label, backup_keep, backup_max_age)
        y = yaml_rt()
        data = y.load(path.read_text(encoding='utf-8')) or {}
        if kind == 'staff' and name == 'cron':
            sec = data.get('cron')
            if not isinstance(sec, dict) or not ('model' in sec or 'model_provider' in sec):
                lines.append(f'  [{p}] cron.model not found'); continue
            bk()
            sec.pop('model', None); sec.pop('model_provider', None)
            if not sec: data.pop('cron', None)
            write_yaml(path, y, data)
            done += 1; lines.append(f'  [{p}] removed cron.model')
            continue
        if kind == 'staff' and name == 'model':
            sec = data.get('model') if isinstance(data.get('model'), dict) else None
            legacy = data.get(section) if isinstance(data.get(section), dict) else None
            lmod = legacy.get('model') if isinstance(legacy, dict) and isinstance(legacy.get('model'), dict) else None
            if not (sec and ('default' in sec or 'provider' in sec)) and lmod is None:
                lines.append(f'  [{p}] model.default not found'); continue
            bk()
            if sec:
                sec.pop('default', None); sec.pop('provider', None)
                if not sec: data.pop('model', None)
            if lmod is not None:
                del legacy['model']
                if not legacy: data.pop(section, None)
            write_yaml(path, y, data)
            done += 1; lines.append(f'  [{p}] removed model.default')
            continue
        if kind == 'staff':
            segs = name.split('.')
            node, trail, found = data, [], True
            for seg in segs:
                if not isinstance(node, dict) or seg not in node: found = False; break
                trail.append((node, seg)); node = node[seg]
            legacy = data.get(section) if isinstance(data.get(section), dict) else None
            lnode, ltrail, lfound = legacy, [], legacy is not None
            for seg in segs:
                if not isinstance(lnode, dict) or seg not in lnode: lfound = False; break
                ltrail.append((lnode, seg)); lnode = lnode[seg]
            if not found and not lfound and name in data:
                # a key kept flat under its full dotted name (custom or hand-written)
                bk()
                del data[name]
                write_yaml(path, y, data)
                done += 1; lines.append(f'  [{p}] removed {name}')
                continue
            if not found and not lfound and legacy is not None and name in legacy:
                # a legacy flat key, still under the old staff section
                bk()
                del legacy[name]
                if not legacy: data.pop(section, None)
                write_yaml(path, y, data)
                done += 1; lines.append(f'  [{p}] removed {section}.{name}')
                continue
            if found:
                bk()
                del trail[-1][0][trail[-1][1]]
                for parent, seg in reversed(trail[:-1]):
                    if not parent[seg]: del parent[seg]
                write_yaml(path, y, data)
                done += 1; lines.append(f'  [{p}] removed {name}')
                continue
            if lfound:
                # a legacy config: the key still lives under the old staff section
                bk()
                del ltrail[-1][0][ltrail[-1][1]]
                for parent, seg in reversed(ltrail[:-1]):
                    if not parent[seg]: del parent[seg]
                if not legacy: data.pop(section, None)
                write_yaml(path, y, data)
                done += 1; lines.append(f'  [{p}] removed {section}.{name}')
                continue
            lines.append(f'  [{p}] {name} not found'); continue
        if name not in (data.get(section) or {}): lines.append(f'  [{p}] {section}.{name} not found'); continue
        bk()
        del data[section][name]
        write_yaml(path, y, data)
        done += 1; lines.append(f'  [{p}] removed {section}.{name}')
    return done, lines
