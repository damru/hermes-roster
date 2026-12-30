"""The plugin around the engine: its three halves carry one name, its commands rebuild the CLI's arguments, the gateway alone runs the autopilot, and the data folder follows `XDG_DATA_HOME`."""
import importlib.util, json, os, re, sys, tempfile, types
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
from hermes_roster import api, store

tmp = Path(tempfile.mkdtemp())
os.environ['XDG_DATA_HOME'] = str(tmp/'xdg')
assert store.data_dir() == tmp/'xdg'/'hermes-roster', store.data_dir()
assert store.env_file() == tmp/'xdg'/'hermes-roster'/'.env'
assert store.default_weights() == tmp/'xdg'/'hermes-roster'/'roster-weights.json'
assert store.data_path('nous') == tmp/'xdg'/'hermes-roster'/'data-nous.json'
del os.environ['XDG_DATA_HOME']
old_home = {k: os.environ.get(k) for k in ('HOME', 'USERPROFILE')}
os.environ.update({k: str(tmp) for k in old_home})
assert store.data_dir() == tmp/'.local/share/hermes-roster'
os.environ.update({k: v for k, v in old_home.items() if v is not None})
os.environ['XDG_DATA_HOME'] = str(tmp/'xdg')
print('ok data folder')

manifest = (ROOT/'plugin.yaml').read_text(encoding='utf-8')
assert re.search(r'^name: roster$', manifest, re.M) and re.search(r'^version: \d+\.\d+\.\d+$', manifest, re.M), manifest
assert json.loads((ROOT/'dashboard/manifest.json').read_text(encoding='utf-8')) == {'name': 'roster', 'api': 'plugin_api.py'}
assert "id: 'roster'" in (ROOT/'desktop/plugin.js').read_text(encoding='utf-8')
assert not (ROOT/'pyproject.toml').exists(), 'a pyproject.toml with dependencies makes Hermes rebuild its environment when the plugin is enabled'
reserved = [p for d in ('docs', 'src', 'tests', 'dashboard', 'desktop', 'data') for p in (ROOT/d).rglob('*') if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', p.name)]
assert not reserved, f'Windows refuses these names, so Hermes cannot clone the plugin there: {reserved}'
print('ok manifests')


class Plugin:
    """The part of `hermes_sdk.Plugin` the plugin uses: records what is declared."""
    def __init__(self): self.commands = {}
    def cli_command(self, name, description='', arguments=()): return lambda fn: self.commands.__setitem__(name, (fn, description, arguments)) or fn
    def setup(self, fn): self.start = fn; return fn


sdk = types.ModuleType('hermes_sdk')
sdk.Plugin = Plugin
sdk.CliArgument = lambda name, help='', **kw: types.SimpleNamespace(name=name, help=help, **kw)
sdk.CliResult = lambda text, status: (text, status)
sys.modules['hermes_sdk'] = sdk
spec = importlib.util.spec_from_file_location('roster_plugin', ROOT/'__init__.py', submodule_search_locations=[str(ROOT)])
mod = importlib.util.module_from_spec(spec); sys.modules['roster_plugin'] = mod; spec.loader.exec_module(mod)

assert set(mod.plugin.commands) == {'roster ' + n for n in ('select', 'update', 'refresh', 'refresh-scores', 'autopilot', 'serve', 'revert', 'remove', 'backups', 'restore', 'profiles')}
assert all(d for _, d, _ in mod.plugin.commands.values()), 'every command needs a help text'
names = {a.name for _, _, args in mod.plugin.commands.values() for a in args}
assert not names & {'--profile', '--continue', '--resume', '-p'}, 'Hermes reads these options itself'


def command(name, /, **given):
    """(argv given to the CLI, exit code) of a command that Hermes parsed as `given`."""
    fn, _, args = mod.plugin.commands['roster ' + name]
    seen = []
    real, mod.roster.main = mod.roster.main, lambda argv, settings=None: seen.append(argv) or 3
    dest = lambda a: a.name.lstrip('-').replace('-', '_')
    try: return seen, fn(None, {**{dest(a): False if a.flag else None for a in args}, **given})[1]
    finally: mod.roster.main = real


assert command('update', axis=('coding=1', 'economy=0'), dry_run=True, delta='-1', profiles='ada,default') == ([['update', '--delta=-1', '--axis=coding=1', '--axis=economy=0', '--dry-run', '--profiles=ada,default']], 3)
assert command('remove', type='alias', name='x', all=True) == ([['remove', 'alias', 'x', '--all']], 3)
assert command('restore', backup='1') == ([['restore', '--backup=1']], 3)
fn, _, args = mod.plugin.commands['roster select']
assert fn(None, {**{a.name.lstrip('-').replace('-', '_'): None for a in args}, 'delta': 'x'})[1] == 2, 'a value argparse refuses is exit code 2'
fn, _, args = mod.plugin.commands['roster serve']
seen = []
real, mod.roster.main = mod.roster.main, lambda argv, settings=None: seen.append((argv, settings)) or 0
real_settings, mod._serve_settings = mod._serve_settings, lambda: {'serve': {'port': 9123, 'lan': True}}
try:
    rc = fn(None, {a.name.lstrip('-').replace('-', '_'): False if a.flag else None for a in args})[1]
finally:
    mod.roster.main = real
    mod._serve_settings = real_settings
assert rc == 0
assert seen == [(['serve'], {'serve': {'port': 9123, 'lan': True}})]
print('ok commands')

started = []
real, mod.autopilot.start = mod.autopilot.start, lambda *a: started.append(a) or 'stop'
for role in ('cli', 'tui', 'worker', 'gateway'):
    cleanups = []
    mod.plugin.start(types.SimpleNamespace(services=types.SimpleNamespace(process_role=role), on_cleanup=cleanups.append))
    assert (len(started), cleanups) == ((1, ['stop']) if role == 'gateway' else (0, [])), (role, started)
mod.autopilot.start = real
print('ok autopilot thread')

label, url = api.version_info()
assert re.fullmatch('[0-9a-f]{7}', label) and url.startswith('https://github.com/damru/hermes-roster/commit/' + label), (label, url)
assert api.version_info(str(tmp/'a'/'b'/'api.py')) == ('dev', None)
print('ok footer version')
