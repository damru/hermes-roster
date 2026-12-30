"""Project files shared by the CLI and the web app: one data folder, the catalogs, the weights file and its saved snapshot, the env file, and the config backups."""
import json
import os
import shutil
import tempfile
from pathlib import Path

from . import catalog


def _repo_root():
    """The checkout root when running from a clone (`<root>/src/hermes_roster/store.py` under a `pyproject.toml` that names this project), else None — an installed copy has no checkout around it."""
    root = Path(__file__).resolve().parent.parent.parent
    try: head = (root/'pyproject.toml').read_text(encoding='utf-8')[:400]
    except OSError: return None
    return root if 'hermes-roster' in head and (root/'data').is_dir() else None


def data_dir():
    """The one data folder: `$XDG_DATA_HOME/hermes-roster`, else `~/.local/share/hermes-roster`. Created when missing. `XDG_DATA_HOME` is the standard base; there is no ROSTER_DATA and no clone special case."""
    base = os.environ.get('XDG_DATA_HOME')
    d = (Path(base).expanduser()/'hermes-roster') if base else Path.home()/'.local/share/hermes-roster'
    try: d.mkdir(parents=True, exist_ok=True)
    except OSError: pass
    return d


def env_file():
    """The `.env` file, inside the data folder. There is no ROSTER_ENV."""
    return data_dir()/'.env'


def backup_dir():
    """Where the config.yaml backups live: `<data>/backups`, mirrored per profile."""
    return data_dir()/'backups'


def backup_policy(keep=None, max_age_days=None):
    """(keep, max_age_days) for the backups: arguments win, else ROSTER_BACKUP_KEEP / ROSTER_BACKUP_MAX_AGE. 0 keep = unlimited, 0 age = no age limit; negative values are rejected."""
    if keep is None:
        raw = env('ROSTER_BACKUP_KEEP', '10')
        try: keep = int(raw)
        except ValueError: raise ValueError(f'ROSTER_BACKUP_KEEP must be an integer, got {raw!r}')
    if max_age_days is None:
        raw = env('ROSTER_BACKUP_MAX_AGE', '0')
        try: max_age_days = float(raw)
        except ValueError: raise ValueError(f'ROSTER_BACKUP_MAX_AGE must be a number of days, got {raw!r}')
    if keep < 0: raise ValueError('backup keep must be >= 0 (0 = unlimited)')
    if max_age_days < 0: raise ValueError('backup max age must be >= 0 (0 = no limit)')
    return keep, max_age_days


def _copy_file(src, dst, secret=False):
    """Copies `src` to `dst` through a temp file, mode 600 for a secret, 644 otherwise; the old `dst` is replaced atomically."""
    tmp = dst.with_name(dst.name + '.tmp')
    tmp.write_bytes(src.read_bytes())
    os.chmod(tmp, 0o600 if secret else 0o644)
    st = src.stat()
    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(tmp, dst)


def ensure_layout(hermes_root=None, data=None, log=print):
    """Moves the per-install files into the one data folder, once and idempotently.

    Copies `<checkout>/.env` to `<data>/.env` and the weights family (`roster-weights.json`,
    `roster-weights.saved.json`, `autopilot.json`) from `<hermes_root>/.roster/` when the
    data copy is missing or older. Never deletes the old files; returns the copies made.
    """
    explicit_data = data is not None
    data = Path(data or data_dir())
    data.mkdir(parents=True, exist_ok=True)
    copied = []
    root = _repo_root()
    if not explicit_data and root:
        clone_data = root/'data'
        if clone_data.is_dir() and clone_data.resolve() != data.resolve():
            for item in sorted(clone_data.iterdir()):
                if item.name in ('weights.example.json', '.env', 'roster-weights.json', 'roster-weights.saved.json', 'autopilot.json'): continue
                dst = data/item.name
                if item.is_dir():
                    if item.name == 'backups':
                        shutil.copytree(item, dst, dirs_exist_ok=True); copied.append(dst)
                elif not dst.exists() or item.stat().st_mtime > dst.stat().st_mtime:
                    _copy_file(item, dst); copied.append(dst)
        env_legacy = root/'.env' if (root/'.env').is_file() else (clone_data/'.env' if (clone_data/'.env').is_file() else None)
        if env_legacy and not (data/'.env').exists():
            _copy_file(env_legacy, data/'.env', secret=True)
            copied.append(data/'.env')
    if hermes_root:
        legacy = Path(hermes_root)/'.roster'
        for name in ('roster-weights.json', 'roster-weights.saved.json', 'autopilot.json'):
            src, dst = legacy/name, data/name
            if src.is_file() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime):
                _copy_file(src, dst)
                copied.append(dst)
    if copied: log('migrated: ' + ', '.join(str(p) for p in copied))
    return copied


def default_weights():
    """The weights file: `<data>/roster-weights.json`."""
    return data_dir()/'roster-weights.json'


def env(name, default=None):
    """A setting: the environment variable `name` when it is set, else its line in roster's `.env` file, else `default`. The file is read at each call and never copied into the environment, so a key added while Hermes runs is seen at once and stays private to roster."""
    if os.environ.get(name): return os.environ[name]
    try: lines = env_file().read_text(encoding='utf-8').splitlines()
    except OSError: lines = []
    for l in lines:
        k, sep, v = l.partition('=')
        if sep and k.strip().removeprefix('export ').strip() == name: return v.strip().strip('\'"') or default
    return default


def set_env_var(path, key, value):
    """Writes `KEY=value` in a `.env` file, replacing the line that already sets it or appending one, the other lines untouched; the file is created mode 600 and written through a temporary file. Returns the path."""
    path = Path(path)
    try: lines = path.read_text(encoding='utf-8').splitlines()
    except OSError: lines = []
    out, done = [], False
    for l in lines:
        k = l.partition('=')[0].strip().removeprefix('export ').strip()
        if k == key and not l.lstrip().startswith('#'):
            if not done: out.append(f'{key}={value}'); done = True
            continue
        out.append(l)
    if not done: out.append(f'{key}={value}')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def atomic_json(path, obj):
    """Writes `obj` as JSON to `path` through a temporary file in the same folder, so a reader never sees a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def snapshot_path(weights_path):
    """File holding the weights used by the last write to Hermes, next to the weights file (roster-weights.json -> roster-weights.saved.json)."""
    p = Path(weights_path)
    return p.with_name(p.stem + '.saved.json')


def pick_providers(v):
    """'nous', ['nous', 'openrouter'] or 'all' -> list of known providers, without duplicates, in catalog order. 'all' means those whose data file was generated."""
    v = [v] if isinstance(v, str) else list(v)
    if 'all' in v: return [k for k in catalog.PROVIDERS if data_path(k).is_file()] or list(catalog.PROVIDERS)
    bad = [k for k in v if k not in catalog.PROVIDERS]
    if bad or not v: raise ValueError('unknown provider: ' + ', '.join(bad or ['(empty list)']))
    return [k for k in catalog.PROVIDERS if k in v]


def data_path(provider, explicit=None):
    """<data>/data-<provider>.json, generated by `roster refresh`, unless `explicit`."""
    return Path(explicit) if explicit else data_dir()/f'data-{provider}.json'


def merged_data(providers, explicit=None):
    """Merged data of the given providers (each model carries its provider in `src`). ValueError when a data file was never generated."""
    missing = [data_path(k, explicit) for k in providers if not data_path(k, explicit).is_file()]
    if missing: raise ValueError(f'{missing[0].name} not found: run `roster refresh` first')
    return catalog.merge([(k, json.loads(data_path(k, explicit).read_text(encoding='utf-8'))) for k in providers])
