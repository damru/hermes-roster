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

# Footer version: an installed wheel reports its release, a repo run reports the short commit sha.
server.pkg_version = lambda name: '0.2.0'
assert server.version_info('/x/site-packages/hermes_roster/server.py') == ('v0.2.0', 'https://github.com/damru/hermes-roster/releases/tag/v0.2.0')
repo_file = Path(__file__).resolve().parent.parent / 'src' / 'hermes_roster' / 'server.py'
label, url = server.version_info(str(repo_file))
assert len(label) == 7 and all(c in '0123456789abcdef' for c in label), label
assert url.startswith('https://github.com/damru/hermes-roster/commit/') and url.endswith(label) is False and len(url.rsplit('/', 1)[1]) == 40, url
assert server.version_info(str(Path(tempfile.mkdtemp()) / 'server.py')) == ('dev', None)
print('ok footer version')
print('ok packaging')
