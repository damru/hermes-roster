"""Packaging: the installed artefact carries every module and the page, and the data folder follows `ROSTER_DATA`."""
import os, sys, tempfile
from importlib import resources
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))

import hermes_roster
from hermes_roster import autopilot, catalog, engine, hermes, llmstats, providers, roster, server, store

for mod in (autopilot, catalog, engine, hermes, llmstats, providers, roster, server, store):
    assert mod.__name__.startswith('hermes_roster.'), mod.__name__

page = resources.files('hermes_roster').joinpath('roster.html')
assert page.is_file(), 'roster.html must ship inside the package'
assert b'Hermes Roster' in page.read_bytes()
assert callable(roster.main)

tmp = Path(tempfile.mkdtemp())
os.environ['ROSTER_DATA'] = str(tmp/'state')
os.environ.pop('XDG_DATA_HOME', None)
assert store.data_dir() == tmp/'state', store.data_dir()
assert store.env_file() == tmp/'state'/'.env', store.env_file()
assert store.default_weights() == tmp/'state'/'roster-weights.json'
assert store.data_path('nous') == tmp/'state'/'data-nous.json'
del os.environ['ROSTER_DATA']
print('ok packaging')
