"""Packaging: the installed artefact carries every module and the page, and the data folder follows `XDG_DATA_HOME`."""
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
os.environ['XDG_DATA_HOME'] = str(tmp/'xdg')
os.environ.pop('ROSTER_DATA', None)
assert store.data_dir() == tmp/'xdg'/'hermes-roster', store.data_dir()
assert store.env_file() == tmp/'xdg'/'hermes-roster'/'.env'
assert store.default_weights() == tmp/'xdg'/'hermes-roster'/'roster-weights.json'
assert store.data_path('nous') == tmp/'xdg'/'hermes-roster'/'data-nous.json'
del os.environ['XDG_DATA_HOME']

# default: the XDG base default, with no clone special case
old_home = {k: os.environ.get(k) for k in ('HOME', 'USERPROFILE')}
os.environ.update({k: str(tmp) for k in old_home})
assert store.data_dir() == tmp/'.local/share/hermes-roster'
assert store.env_file() == tmp/'.local/share/hermes-roster'/'.env'
os.environ.update({k: v for k, v in old_home.items() if v is not None})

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
