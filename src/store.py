"""Project files shared by the CLI and the web app: data catalogs, weights file and its saved snapshot."""
import json
import os
import tempfile
from pathlib import Path

import catalog

DATA = Path(__file__).resolve().parent.parent/'data'
WEIGHTS = DATA/'roster-weights.json'


def atomic_json(path, obj):
    """Writes `obj` as JSON to `path` through a temporary file in the same folder, so a reader never sees a half-written file."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def snapshot_path(weights_path):
    """File holding the weights used by the last write to Hermes, next to the weights file (roster-weights.json -> roster-weights.saved.json)."""
    p = Path(weights_path)
    return p.with_name(p.stem + '.saved.json')


def pick_providers(v):
    """'nous', ['nous', 'openrouter'] or 'all' -> list of known providers, without duplicates, in catalog order."""
    v = [v] if isinstance(v, str) else list(v)
    if 'all' in v: return list(catalog.PROVIDERS)
    bad = [k for k in v if k not in catalog.PROVIDERS]
    if bad or not v: raise ValueError('unknown provider: ' + ', '.join(bad or ['(empty list)']))
    return [k for k in catalog.PROVIDERS if k in v]


def data_path(provider, explicit=None):
    return Path(explicit) if explicit else DATA/('data.json' if provider == 'nous' else f'data-{provider}.json')


def merged_data(providers, explicit=None):
    """Merged data of the given providers (each model carries its provider in `src`)."""
    return catalog.merge([(k, json.loads(data_path(k, explicit).read_text(encoding='utf-8'))) for k in providers])
