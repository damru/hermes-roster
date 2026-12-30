"""Test support: builds the data files from the committed fixtures into a temporary folder and points roster at it by patching `store.data_dir`."""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT/'tests'/'fixtures'
BUILT = Path(tempfile.gettempdir())/'roster-test-data'
PROVIDERS = ('nous', 'openrouter')


def stale():
    """True when a built file is missing or older than a fixture or a source file."""
    import os
    sources = [*FIXTURES.iterdir(), *(ROOT/'src/hermes_roster').glob('*.py'), *(ROOT/'src/hermes_roster').glob('*.html')]
    newest = max(p.stat().st_mtime for p in sources)
    return any(not (BUILT/f'data-{k}.json').is_file() or (BUILT/f'data-{k}.json').stat().st_mtime < newest for k in PROVIDERS)


def use_fixture_data():
    """Generates data-<provider>.json from tests/fixtures (once, reused by later runs), points roster at the folder by patching `store.data_dir`, and returns it."""
    from hermes_roster import catalog, store
    if stale():
        BUILT.mkdir(exist_ok=True)
        scores = (FIXTURES/'llmstats.txt').read_text(encoding='utf-8')
        for k in PROVIDERS:
            d = catalog.build(k, json.loads((FIXTURES/f'{k}.json').read_text(encoding='utf-8')), scores)
            d['fetched_at'] = '2026-01-01'
            (BUILT/f'data-{k}.json').write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
    old = store.data_dir
    store.data_dir = lambda: BUILT
    return BUILT


def ops(profiles=(), **work):
    """The `ops` of an `Api` for a Hermes with these profiles; `work` gives the functions a test needs, the others are missing."""
    info = {'detected': bool(profiles), 'profiles': [{'name': n, 'description': ''} for n in profiles], 'aux': []}
    return SimpleNamespace(hermes_info=lambda: info, **work)
