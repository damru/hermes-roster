"""CLI and Hermes tests without touching a real Hermes: simulated execution (fake run), temporary config files, dry-run."""
import argparse, os, importlib.util, io, json, re, sys, tempfile, contextlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
from hermes_roster import roster as h, hermes as H, store
import support
support.use_fixture_data()
SCORES = str(support.FIXTURES/'llmstats.txt')

HAVE_RUAMEL = importlib.util.find_spec('ruamel') is not None
real_yaml_rt = H.yaml_rt
def no_ruamel(): raise ImportError('ruamel.yaml')
tmp = Path(tempfile.mkdtemp()); store.default_weights = lambda: tmp/'absent-weights.json'; cfgp = tmp/'config.yaml'; CFG0 = 'model: {default: x}\n'; cfgp.write_text(CFG0)
_real_backup_dir = store.backup_dir; store.backup_dir = lambda: tmp/'backups'
_real_ensure_layout = store.ensure_layout
def _ensure_layout(**kw):
    if 'data' in kw: return _real_ensure_layout(**kw)
    return []
store.ensure_layout = _ensure_layout
def backups(): return list((tmp/'backups').glob('**/config.yaml.roster.bak-*'))
real_root = H.hermes_root
os.environ['HOME'] = os.environ['USERPROFILE'] = str(tmp)
(tmp/'hh').mkdir(); (tmp/'hh'/'config.yaml').write_text(CFG0)
assert real_root('~/hh') == tmp/'hh', real_root('~/hh')
os.environ['HERMES_HOME'] = str(tmp/'hh'/'profiles'/'ada')
assert real_root() == tmp/'hh', 'under a profile, the root is still the Hermes root'
del os.environ['HERMES_HOME']
H.hermes_root = lambda explicit=None: Path(explicit) if explicit else None
assert h.weights_file(argparse.Namespace(weights=None, hermes_home=str(tmp/'hh'))) == store.default_weights()
assert h.weights_file(argparse.Namespace(weights='x.json', hermes_home=str(tmp/'hh'))) == Path('x.json')
assert h.weights_file(argparse.Namespace(weights=None, hermes_home=None)) == store.default_weights()
calls = []
class R:
    def __init__(s, out='', code=0): s.stdout, s.stderr, s.returncode = out, '', code
def fake(cmd, **kw):
    calls.append(cmd)
    return R(str(cfgp)) if cmd[-1] == 'path' else R()
def run(argv, runner=fake, exe='X.exe'):
    old = H.find_hermes; H.find_hermes = lambda e=None: exe
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sys.argv = ['roster.py'] + argv
            code = patched_main(runner)
        return code, buf.getvalue()
    finally: H.find_hermes = old
def patched_main(runner):
    orig = h.cmd_update
    h.cmd_update = lambda a, run=runner: orig(a, run)
    try: return h.main()
    finally: h.cmd_update = orig
live = str(tmp/'live.json')
home = tmp/'home'; (home/'profiles'/'ada').mkdir(parents=True); (home/'profiles'/'newbie').mkdir(); (home/'profiles'/'Bad Name').mkdir()
(home/'config.yaml').write_text('x: 1\n'); (home/'SOUL.md').write_text('# Title\n\nDefault agent.\n\nSuite.')
(home/'profiles'/'ada'/'profile.yaml').write_text('description: "Dev and infra"\n'); (home/'profiles'/'newbie'/'SOUL.md').write_text('I am a new profile.')
Hh = ['--hermes-home', str(home)]
found = H.discover_profiles(H.hermes_root(str(home)))
assert [p['name'] for p in found] == ['default', 'ada', 'newbie'], found
assert [p['description'] for p in found] == ['Default agent.', 'Dev and infra', 'I am a new profile.'], found
code, out = run(['profiles', '--out', str(tmp/'p.json')] + Hh); assert code == 0 and json.loads((tmp/'p.json').read_text(encoding='utf-8'))['hermes_profiles'][1]['name'] == 'ada', out
calls.clear(); code, out = run(['update', '--live-file', live] + Hh); assert code == 0 and not calls and Path(live).exists(), (code, out, calls)
d = json.loads(Path(live).read_text(encoding='utf-8')); assert d['selection']['profiles']['ada']['free']['name'] and d['selection']['auxiliary']['mcp']
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--profile', 'ada']); assert code == 0 and not calls and 'model_aliases.deep.model' in out and 'web_extract' not in out, out
H.yaml_rt = no_ruamel
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--profile', 'ada']); assert code == 0, out
import hermes_roster.engine as _engine
sets = [c for c in calls if 'set' in c]; assert calls[0][-1] == 'path' and '-p' in calls[0] and len(sets) == 2*(len(_engine.DEFAULT_ALIASES)+1)+3*18, (len(sets), calls[:3])
assert backups(), 'backup missing'
assert (tmp/'absent-weights.saved.json').is_file()
ticks = []
steps = [('default', 'a.%d' % i, 'v') for i in range(4)] + [('ada', 'b.%d' % i, 'v') for i in range(4)]
paths = {'default': tmp/'cd.yaml', 'ada': tmp/'ca.yaml'}
for f in paths.values(): f.write_text('x: 1\n')
calls.clear(); H.apply_to_hermes('X.exe', steps, paths, fake, None, lambda d, t: ticks.append((d, t)))
assert sorted(ticks) == [(i, 8) for i in range(1, 9)], ticks
order = [c[-2] for c in calls if 'set' in c and '-p' not in c]; assert order == ['a.%d' % i for i in range(4)], order
def failing(cmd, **kw): return R(str(cfgp)) if cmd[-1] == 'path' else R('', 1)
code, out = run(['update', '--live-file', live, '--apply', '--profile', 'ada'], runner=failing); assert code == 5, out
H.yaml_rt = real_yaml_rt
# backups: data folder, per-profile mirror, retention keep/age, policy env, migration from .roster
(root_cfg := tmp/'cfg'/'config.yaml').parent.mkdir(parents=True)
(root_cfg).write_text('x: 1\n')
ada_cfg = tmp/'cfg'/'profiles'/'ada'/'config.yaml'; ada_cfg.parent.mkdir(parents=True); ada_cfg.write_text('x: 1\n')
b = H.backup(root_cfg, None, keep=0)
assert b.parent == tmp/'backups' and b.name.startswith('config.yaml.roster.bak-') and (os.name == 'nt' or b.stat().st_mode & 0o777 == 0o600)
assert os.name == 'nt' or (tmp/'backups').stat().st_mode & 0o777 == 0o700
b = H.backup(ada_cfg, 'ada', keep=0)
assert b.parent == tmp/'backups'/'profiles'/'ada'
for f in backups(): f.unlink()
for _ in range(3): H.backup(root_cfg, None, keep=2)
assert len(list((tmp/'backups').glob('config.yaml.roster.bak-*'))) == 2
for f in backups(): f.unlink()
old = tmp/'backups'/'config.yaml.roster.bak-20200101T000000000000Z'; old.write_text('old')
H.backup(root_cfg, None, keep=0, max_age_days=1)
assert not old.exists() and len(list((tmp/'backups').glob('config.yaml.roster.bak-*'))) == 1
same_ts = tmp/'same'; same_ts.mkdir()
for suffix in ('', '-1', '-2'): (same_ts/f'config.yaml.roster.bak-20260101T000000000000Z{suffix}').write_text('x')
assert len(H.prune_backups(same_ts, 1, 0, protect=same_ts/'config.yaml.roster.bak-20260101T000000000000Z-2')) == 2, 'backups of the same instant are pruned too'
os.environ['ROSTER_BACKUP_KEEP'] = '3'; os.environ['ROSTER_BACKUP_MAX_AGE'] = '2'
assert store.backup_policy() == (3, 2.0)
os.environ.pop('ROSTER_BACKUP_KEEP'); os.environ.pop('ROSTER_BACKUP_MAX_AGE')
for f in backups(): f.unlink()
H.apply_to_hermes('X.exe', [('default', 'k', 'v')], {'default': root_cfg}, fake, None, None, 1, 0)
assert len(list((tmp/'backups').glob('config.yaml.roster.bak-*'))) == 1
before = len(backups())
rmroot5 = tmp/'rmroot5'; rmroot5.mkdir(); (rmroot5/'config.yaml').write_text('auxiliary:\n  z:\n    model: m\n    provider: nous\n')
H.remove_entries(rmroot5, 'aux', 'z', ['default'], backup_keep=0, backup_max_age=0)
assert len(backups()) == before + 1
assert not list(rmroot5.glob('config.yaml.roster.bak-*'))
assert all(tmp/'backups' in p.parents for p in backups())
# list/restore: newest first, index and filename, pre-restore backup, dry-run, profile, rejections
for f in backups(): f.unlink()
rr = tmp/'restore-root'; (rr/'profiles'/'p').mkdir(parents=True)
(rr/'config.yaml').write_text('a: old\n')
b_old = H.backup(rr/'config.yaml', None, keep=0)
(rr/'config.yaml').write_text('a: current\n')
b_new = H.backup(rr/'config.yaml', None, keep=0)
entries = H.list_backups('default')
assert len(entries) == 2 and entries[0][1] == b_new and entries[1][1] == b_old
cfg, src, prev = H.restore_backup(rr, 'default', '2', backup_keep=0, backup_max_age=0)
assert cfg == rr/'config.yaml' and src == b_old and prev is not None
assert (rr/'config.yaml').read_text() == 'a: old\n' and prev.read_text() == 'a: current\n'
(rr/'config.yaml').write_text('a: current\n')
H.restore_backup(rr, 'default', '1', backup_keep=0, backup_max_age=0, dry_run=True)
assert (rr/'config.yaml').read_text() == 'a: current\n'
(rr/'profiles'/'p'/'config.yaml').write_text('p: old\n')
H.backup(rr/'profiles'/'p'/'config.yaml', 'p', 0, 0)
(rr/'profiles'/'p'/'config.yaml').write_text('p: current\n')
H.backup(rr/'profiles'/'p'/'config.yaml', 'p', 0, 0)
H.restore_backup(rr, 'p', '2', backup_keep=0, backup_max_age=0)
assert (rr/'profiles'/'p'/'config.yaml').read_text() == 'p: old\n'
for bad in ('99', '/etc/passwd'):
    try: H.restore_backup(rr, 'default', bad); raise AssertionError(bad)
    except H.ApplyError: pass
leg = tmp/'hh'/'.roster'; leg.mkdir(exist_ok=True)
(leg/'roster-weights.json').write_text('{"version": 2}')
assert h.weights_file(argparse.Namespace(weights=None, hermes_home=str(tmp/'hh'))) == store.default_weights()
store.ensure_layout(hermes_root=tmp/'hh', data=tmp/'migrated')
assert (tmp/'migrated'/'roster-weights.json').read_text() == '{"version": 2}'
assert (leg/'roster-weights.json').is_file()
assert store.ensure_layout(hermes_root=tmp/'hh', data=tmp/'migrated') == []
newer = tmp/'migrated'/'roster-weights.json'; newer.write_text('{"version": 3}'); os.utime(newer, None)
old_src = leg/'roster-weights.json'; old_src.write_text('{"version": 2}'); os.utime(old_src, (0, 0))
store.ensure_layout(hermes_root=tmp/'hh', data=tmp/'migrated')
assert newer.read_text() == '{"version": 3}'
if HAVE_RUAMEL:
    import ruamel.yaml
    cfgp.write_text(CFG0)
    for b in backups(): b.unlink()
    calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--profile', 'default', '--hermes-home', str(tmp)]); assert code == 0, out
    assert not calls, calls
    doc = ruamel.yaml.YAML(typ='safe').load(cfgp.read_text(encoding='utf-8'))
    assert doc['model'] == {'default': 'x'} and doc['model_aliases']['deep']['model'] and isinstance(doc['auxiliary']['vision']['fallback_chain'], list), doc
    assert len(backups()) == 1 and '0 change(s)' not in out
    for b in backups(): b.unlink()
    code, out = run(['update', '--live-file', live, '--apply', '--profile', 'default', '--hermes-home', str(tmp)]); assert code == 0 and '0 change(s)' in out and not backups(), out
    doc['model_aliases']['deep']['model'] = 'tampered'
    with cfgp.open('w', encoding='utf-8') as f: H.yaml_rt().dump(doc, f)
    code, out = run(['update', '--live-file', live, '--apply', '--profile', 'default', '--hermes-home', str(tmp)]); assert code == 0 and '1 change(s)' in out and 'tampered ->' in out, out
    why = H.apply_direct(cfgp, [('default', 'model.default.deeper', 'v')]); assert why and 'non-mapping' in why, why
    dp = tmp/'cd.yaml'; dp.write_text('x: 1\n'); ticks = []
    H.apply_to_hermes('X.exe', steps[:4], {'default': dp}, fake, None, lambda d, t: ticks.append((d, t)))
    assert ticks == [(4, 4)] and ruamel.yaml.YAML(typ='safe').load(dp.read_text(encoding='utf-8'))['a'] == {'0': 'v', '1': 'v', '2': 'v', '3': 'v'}
    cur = H.read_current({'default': (dp, ['a.0', 'a.9'])}); assert cur == {'default': {'a.0': 'v'}}, cur
    rm = tmp/'rm.yaml'; rm.write_text('model_aliases:\n  x: {model: m}\n  y: {model: n}\nauxiliary:\n  z: {model: o}\n')
    for b in backups(): b.unlink()
    rmroot = tmp/'rmroot'; rmroot.mkdir(); (rmroot/'config.yaml').write_text(rm.read_text())
    assert H.remove_entries(rmroot, 'alias', 'x', ['default'])[0] == 1 and H.remove_entries(rmroot, 'alias', 'x', ['default'])[0] == 0
    left = ruamel.yaml.YAML(typ='safe').load((rmroot/'config.yaml').read_text()); assert left == {'model_aliases': {'y': {'model': 'n'}}, 'auxiliary': {'z': {'model': 'o'}}}, left
    assert backups() and h.main(['remove', 'aux', 'z', '--hermes-home', str(rmroot)]) == 0
    rm2 = tmp/'rm2.yaml'; rm2.write_text('staff:\n  team:\n    review:\n      model: m1\n      provider: nous\n    other:\n      model: m2\n      provider: nous\n  solo:\n    model: m3\n    provider: nous\n')
    rmroot2 = tmp/'rmroot2'; rmroot2.mkdir(); (rmroot2/'config.yaml').write_text(rm2.read_text())
    assert H.remove_entries(rmroot2, 'staff', 'team.review', ['default'])[0] == 1
    left2 = ruamel.yaml.YAML(typ='safe').load((rmroot2/'config.yaml').read_text())
    assert left2 == {'staff': {'team': {'other': {'model': 'm2', 'provider': 'nous'}}, 'solo': {'model': 'm3', 'provider': 'nous'}}}, left2
    assert H.remove_entries(rmroot2, 'staff', 'solo', ['default'])[0] == 1
    assert ruamel.yaml.YAML(typ='safe').load((rmroot2/'config.yaml').read_text()) == {'staff': {'team': {'other': {'model': 'm2', 'provider': 'nous'}}}}
    assert H.remove_entries(rmroot2, 'staff', 'team.other', ['default'])[0] == 1
    assert ruamel.yaml.YAML(typ='safe').load((rmroot2/'config.yaml').read_text()) == {}, 'the emptied staff section must go'
    assert h.main(['remove', 'staff', 'team.other', '--hermes-home', str(rmroot2)]) == 1, 'a second removal finds nothing'
    rm4 = tmp/'rm4.yaml'; rm4.write_text('team:\n  review:\n    model: m1\n    provider: nous\n  other:\n    model: m2\n    provider: nous\nsolo:\n  model: m3\n  provider: nous\n')
    rmroot4 = tmp/'rmroot4'; rmroot4.mkdir(); (rmroot4/'config.yaml').write_text(rm4.read_text())
    assert H.remove_entries(rmroot4, 'staff', 'team.review', ['default'])[0] == 1
    left4 = ruamel.yaml.YAML(typ='safe').load((rmroot4/'config.yaml').read_text())
    assert left4 == {'team': {'other': {'model': 'm2', 'provider': 'nous'}}, 'solo': {'model': 'm3', 'provider': 'nous'}}, left4
    assert H.remove_entries(rmroot4, 'staff', 'team.other', ['default'])[0] == 1
    assert ruamel.yaml.YAML(typ='safe').load((rmroot4/'config.yaml').read_text()) == {'solo': {'model': 'm3', 'provider': 'nous'}}, 'the emptied parent goes'
    (rmroot4/'config.yaml').write_text('model:\n  default: m1\n  provider: nous\n  temperature: 0.2\n')
    assert H.remove_entries(rmroot4, 'staff', 'model', ['default'])[0] == 1
    assert ruamel.yaml.YAML(typ='safe').load((rmroot4/'config.yaml').read_text()) == {'model': {'temperature': 0.2}}, 'the model key removes model.default and model.provider only'
    rm3 = tmp/'rm3.yaml'; rm3.write_text('cron:\n  model: m9\n  model_provider: nous\n  script_timeout: 600\n')
    rmroot3 = tmp/'rmroot3'; rmroot3.mkdir(); (rmroot3/'config.yaml').write_text(rm3.read_text())
    assert H.remove_entries(rmroot3, 'staff', 'cron', ['default'])[0] == 1
    assert ruamel.yaml.YAML(typ='safe').load((rmroot3/'config.yaml').read_text()) == {'cron': {'script_timeout': 600}}, 'the cron model pair goes, the other cron settings stay'
    assert H.remove_entries(rmroot3, 'staff', 'cron', ['default'])[0] == 0, 'a second removal finds nothing'
    (rmroot3/'config.yaml').write_text('cron:\n  script_timeout: 600\n')
    assert H.remove_entries(rmroot3, 'staff', 'cron', ['default'])[0] == 0, 'no cron model pair, nothing removed'
    assert h.main(['remove', 'staff', 'cron', '--hermes-home', str(rmroot3)]) == 1
    code, out = run(['update', '--live-file', live, '--apply', '--profile', 'default', '--hermes-home', str(tmp), '--set', 'delegation', '--set', 'note']); assert code == 0, out
    doc = ruamel.yaml.YAML(typ='safe').load(cfgp.read_text(encoding='utf-8'))
    assert all(set(doc[k]) == {'model', 'provider'} and isinstance(doc[k]['model'], str) and doc[k]['model'] for k in ('delegation', 'note')), {k: doc.get(k) for k in ('delegation', 'note')}
    code, out = run(['update', '--live-file', live, '--apply', '--profile', 'default', '--hermes-home', str(tmp), '--set', 'delegation', '--set', 'note'])
    assert code == 0 and 'delegation.model: ' in out and '(unchanged)' in out, out
    cfgp.write_text(CFG0)
else: print('skipped: direct write tests (pip install ruamel.yaml)')
H.yaml_rt = no_ruamel
assert H.read_current({'default': (cfgp, ['model'])}) == {} and H.remove_entries.__name__
try: H.remove_entries(tmp, 'alias', 'x')
except H.ApplyError as e: assert e.code == 6
else: raise AssertionError('remove without ruamel must fail')
try: H.remove_entries(tmp, 'staff', 'a.b', ['default'])
except H.ApplyError as e: assert e.code == 6
else: raise AssertionError('remove staff without ruamel must fail')
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf): rc = h.main(['remove', 'staff', 'a..b', '--hermes-home', str(tmp)])
assert rc == 1 and 'staff: a..b' in buf.getvalue(), buf.getvalue()
H.yaml_rt = real_yaml_rt
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--all'] + Hh); assert code == 0 and 'profiles: default, ada, newbie' in out and 'model_aliases.deep.model' in out, out
_, res = h.load(argparse.Namespace(weights=None, data=None, delta=None, providers=None))
old = H.find_hermes; H.find_hermes = lambda e=None: 'X.exe'
cfgp.write_text(CFG0)
try: r = H.apply_selection(res, ['default'], dry_run=False, run=fake)
finally: H.find_hermes = old
assert r['applied'] and len(r['files']) == 1 and r['files'][0]['profile'] == 'default' and r['files'][0]['changes'] == r['changed'] and Path(r['files'][0]['backup']).is_file(), r['files']
store.default_weights().write_text('{"version": 2, "delta": 2}', encoding='utf-8')
_, res = h.load(argparse.Namespace(weights=None, data=None, delta=None, providers=None)); assert res['delta'] == 2, res['delta']
store.default_weights().unlink(missing_ok=True)

calls.clear(); code, out = run(['update', '--live-file', live, '--apply'], exe=None); assert code == 3 and not calls
code, out = run(['update', '--live-file', live, '--apply', '--profile', 'ada'], runner=lambda cmd, **kw: R('', 1)); assert code == 4, out
assert H.same('a', 'a') and not H.same('a', 'b') and not H.same(None, 'a') and H.same([{'p': 'x'}], '[{"p": "x"}]') and not H.same([{'p': 'x'}], '[{"p": "y"}]') and not H.same([1], 'not json')
assert H.plan({'profiles': {'default': {}}, 'aliases': [], 'auxiliary': {}}, ['default']) == []
pr = H.hermes_provider
r = {'profiles': {'default': {}}, 'aliases': [], 'auxiliary': {}, 'staff': {'delegation': {'id': 'm1', 'src': 'nous'}, 'model': {'id': 'm2', 'src': 'openrouter'}, 'cron': {'id': 'm3', 'src': 'nous'}, 'empty': None}}
assert H.plan(r, ['default']) == [('default', 'delegation.model', 'm1'), ('default', 'delegation.provider', pr(r['staff']['delegation'])),
                                  ('default', 'model.default', 'm2'), ('default', 'model.provider', pr(r['staff']['model'])),
                                  ('default', 'cron.model', 'm3'), ('default', 'cron.model_provider', pr(r['staff']['cron']))], H.plan(r, ['default'])
print('ok same-plan')
print('ok')

ns = argparse.Namespace(weights=None, data=None, delta=None, providers=['openrouter'])
_, r = h.load(ns)
assert all(v == 'openrouter' for _, k, v in H.plan(r, ['default']) if k.endswith('.provider'))
_, r2 = h.load(argparse.Namespace(weights=None, data=None, delta=None, providers=['all']))
prov2 = {v for _, k, v in H.plan(r2, ['default']) if k.endswith('.provider')}
assert prov2 <= {'nous', 'openrouter'} and r2['profiles']['default']['small']['src'] in prov2
out_t = Path(tempfile.mkdtemp())/'t.json'
assert h.main(['refresh', '--scores', SCORES, '--providers', 'openrouter', '--catalog-file', str(support.FIXTURES/'openrouter.json'), '--out', str(out_t)]) == 0 and out_t.is_file()
assert h.main(['refresh', '--scores', str(out_t.with_name('absent.txt'))]) == 3
print('ok provider')
import shutil
from hermes_roster import catalog, providers
class Flat(providers.Provider):
    name, hermes, key_env, url = 'flat', 'flat', 'FLAT_KEY', 'http://flat.invalid/models'
    def entries(self, raw): return [dict(id='x/' + m['n'], name=m['n'], pin=m['in'], pout=m['out'], free=False, tools=True, vision=False, ctx=1000, skip=None) for m in raw]
providers.PROVIDERS['flat'] = Flat()
first = next(iter(h.catalog.read_scores(Path(SCORES).read_text(encoding='utf-8')).values()))['name']
built = h.catalog.build('flat', [{'n': first, 'in': 1.0, 'out': 2.0}, {'n': 'unscored-model-zzz', 'in': 1.0, 'out': 2.0}], Path(SCORES).read_text(encoding='utf-8'))
assert [m['name'] for m in built['models']] == [first] and built['models'][0]['pin'] == 1.0 and built['log'] == {'no score': 1} and built['n_nous'] == 2, built
del providers.PROVIDERS['flat']
(tmp/'hh'/'profiles'/'ada').mkdir(parents=True); (tmp/'hh'/'config.yaml').write_text("model:\n  provider: nous\nauxiliary:\n  vision:\n    provider: auto\n    model: x\nmodel_aliases:\n  deep:\n    provider: anthropic\n")
(tmp/'hh'/'profiles'/'ada'/'config.yaml').write_text("fallback_providers:\n  - provider: openrouter\n  - provider: custom\n")
assert H.configured_providers(tmp/'hh') == ['nous', 'anthropic', 'openrouter'], H.configured_providers(tmp/'hh')
assert h.hermes_providers(argparse.Namespace(hermes_home=str(tmp/'hh'))) == ['nous', 'openrouter', 'anthropic']
assert h.hermes_providers(argparse.Namespace(hermes_home=None)) == []
md = lambda name, cost, **k: dict(name=name, cost=cost, tool_call=True, modalities={'input': ['text', 'image'], 'output': ['text']}, limit={'context': 5000}, **k)
raw_md = {'models': {'m-1': md(first + ' (latest)', {'input': 3, 'output': 15}), 'm-2': md(first, {'input': 1, 'output': 2}, status='deprecated'),
                    'm-3-free': md(first + ' Free', {'input': 0, 'output': 0}), 'm-4': md(first, {'input': 0, 'output': 0}), 'm-5': md(first, {'input': 1, 'output': 2}, type='speech')}}
ents = {e['id']: e for e in providers.PROVIDERS['anthropic'].entries(raw_md)}
assert {k: v['skip'] for k, v in ents.items()} == {'m-1': None, 'm-2': 'deprecated', 'm-3-free': None, 'm-4': 'unpriced', 'm-5': 'not a text model'}, ents
assert ents['m-1']['name'] == first and ents['m-3-free']['free'] and ents['m-3-free']['name'] == first and ents['m-1']['prov'] == 'anthropic' and ents['m-1']['vision']
assert providers.PROVIDERS['opencode'].entries({'models': {'x': md(first, {'input': 1, 'output': 1}, canonical_model_id='deepseek/x')}})[0]['prov'] == 'deepseek'
downloads, real_http = [], providers.http_json
providers.http_json = lambda url, key=None, timeout=60: downloads.append(url) or {'google': {'v': len(downloads)}, 'mistral': {'v': len(downloads)}}
real_provider, h.refresh_provider = h.refresh_provider, lambda ns, k: print(providers.PROVIDERS[k].fetch()['v'])
try: assert [h.web_refresh(argparse.Namespace(scores=SCORES), ['google', 'mistral']).split() for _ in range(2)] == [['1', '1'], ['2', '2']], downloads
finally: providers.http_json, h.refresh_provider = real_http, real_provider
providers.new_refresh()
real = {k: json.loads((support.FIXTURES/f'{k}.json').read_text(encoding='utf-8')) for k in support.PROVIDERS}
sandbox = Path(tempfile.mkdtemp())
fetched, old_data_dir, old_fetch = [], store.data_dir, catalog.fetch
store.data_dir = lambda: sandbox
catalog.fetch = lambda provider, key=None, timeout=60: fetched.append(provider) or real.get(provider, raw_md)
try:
    scores = SCORES
    assert h.main(['refresh', '--scores', scores, '--out', str(sandbox/'x.json')]) == 2 and not fetched
    assert h.main(['refresh', '--scores', scores, '--catalog-file', str(sandbox/'x.json')]) == 2 and not fetched
    assert h.main(['refresh', '--scores', scores]) == 0 and sorted(fetched) == sorted(h.catalog.PROVIDERS), fetched
    fetched.clear(); assert h.main(['refresh', '--scores', scores, '--hermes-home', str(tmp/'hh')]) == 0 and fetched == ['nous', 'openrouter', 'anthropic'], fetched
    fetched.clear(); assert h.main(['refresh', '--scores', scores, '--providers', 'google,mistral', '--hermes-home', str(tmp/'hh')]) == 0 and fetched == ['google', 'mistral'], fetched
    assert 'data-google.json' in h.web_refresh(argparse.Namespace(scores=scores), ['google']) and (sandbox/'data-google.json').is_file()
    try: h.web_refresh(argparse.Namespace(scores=str(sandbox/'missing.txt')), ['google']); raise SystemExit('missing scores accepted')
    except RuntimeError: pass
    assert (sandbox/'data-nous.json').stat().st_size > 0 and json.loads((sandbox/'data-openrouter.json').read_text(encoding='utf-8'))['provider'] == 'openrouter'
    assert re.fullmatch(r'\d{4}-\d\d-\d\d', json.loads((sandbox/'data-nous.json').read_text(encoding='utf-8'))['fetched_at'])
finally:
    store.data_dir = old_data_dir
    catalog.fetch = old_fetch
print('ok refresh all')

old_data_dir = store.data_dir
store.data_dir = lambda: tmp
class _PF:  # the pid/log files now live in the data folder
    pass
hpf = tmp/'serve.json'
class P:
    pid = 4242
    def poll(s): return None
    def terminate(s): pass
spawned, killed = [], []
args = argparse.Namespace(port=9911, weights=None, hermes_home=None, lan=False, host='127.0.0.1')
assert h.start_background(args, popen=lambda cmd, **kw: spawned.append(cmd) or P(), up=lambda port: True) == 0 and spawned[0][-3:] == ['serve', '--port', '9911'] and json.loads(hpf.read_text()) == {'pid': 4242, 'port': 9911}
assert h.start_background(args, popen=lambda *a, **k: 1/0, up=lambda port: True) == 0 and len(spawned) == 1
lan = argparse.Namespace(port=9913, weights=None, hermes_home=None, lan=True, host='10.0.0.2')
hpf.unlink(); assert h.start_background(lan, popen=lambda cmd, **kw: spawned.append(cmd) or P(), up=lambda port: True) == 0 and '--lan' in spawned[-1] and spawned[-1][spawned[-1].index('--host')+1] == '10.0.0.2'
class Dead(P):
    def poll(s): return 1
hpf.unlink()
assert h.start_background(argparse.Namespace(port=9912, weights=None, hermes_home=None, lan=False, host='127.0.0.1'), popen=lambda cmd, **kw: Dead(), up=lambda port: False, wait=.3) == 1 and not hpf.exists()
hpf.write_text(json.dumps({'pid': 4242, 'port': 9911}))
assert h.cmd_stop(None, kill=lambda pid, sig: killed.append(pid), up=lambda port: False) == 0 and not killed and not hpf.exists()
hpf.write_text(json.dumps({'pid': 4242, 'port': 9911}))
assert h.cmd_stop(None, kill=lambda pid, sig: killed.append(pid), up=lambda port: True) == 0 and killed == [4242] and not hpf.exists()
assert h.cmd_stop(None) == 0
store.data_dir = old_data_dir
print('ok background')

seen = {}
real_run, H.subprocess.run = H.subprocess.run, lambda cmd, **kw: seen.update(kw) or R()
try: H.run_quiet(['x'], capture_output=True)
finally: H.subprocess.run = real_run
assert ('creationflags' in seen) == (h.os.name == 'nt') and seen.get('capture_output'), seen
print('ok quiet run')

# autopilot: headless, its state lives next to the weights, --status and --stop work without `serve`
apw = tmp/'ap-weights.json'; apw.write_text(json.dumps({'version': 2, 'delta': 3.5, 'aliases': {'small': {'floor': 25}}}), encoding='utf-8')
def apstatus(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = h.main(['autopilot', *args, '--weights', str(apw)])
    return rc, buf.getvalue()
(tmp/'autopilot.json').write_text(json.dumps({'enabled': False, 'minutes': 60, 'profiles': ['default']}), encoding='utf-8')
rc, out = apstatus('--status')
assert rc == 0 and 'autopilot: off' in out and 'daemon not running' in out, out
apst = json.loads((tmp/'autopilot.json').read_text(encoding='utf-8'))
apst.update({'enabled': True, 'minutes': 30, 'profiles': ['default']}); (tmp/'autopilot.json').write_text(json.dumps(apst), encoding='utf-8')
rc, out = apstatus('--status')
assert rc == 0 and 'autopilot: on' in out and 'every 30 min' in out and 'next pass:' in out, out
rc, out = apstatus('--stop')
assert rc == 0 and 'no autopilot daemon' in out, out
real_install, h.install_unit = h.install_unit, lambda a: 0
try: rc, out = apstatus('--install', '--minutes', '45', '--profiles', 'ada', '--scores-every', '12')
finally: h.install_unit = real_install
apst = json.loads((tmp/'autopilot.json').read_text(encoding='utf-8'))
assert rc == 0 and (apst['minutes'], apst['profiles'], apst['scores_every']) == (45, ['ada'], 43200), apst
spawned = []
real_alive, h.autopilot.alive = h.autopilot.alive, lambda pid: pid == 4242
try:
    with contextlib.redirect_stdout(io.StringIO()): assert h.start_autopilot(argparse.Namespace(weights=str(apw), hermes_home=None, every=30), popen=lambda cmd, **kw: spawned.append(cmd) or P()) == 0
finally: h.autopilot.alive = real_alive
assert spawned[0][-2:] == ['--every', '30'], spawned
real_start, h.start_autopilot = h.start_autopilot, lambda a, quiet=False: 1
try: ok, msg = h.autopilot_daemon('start', argparse.Namespace(weights=str(apw), hermes_home=None))
finally: h.start_autopilot = real_start
assert not ok and 'autopilot.log' in msg, msg
print('ok autopilot')
# --axis: one weight for a run, no file, the rest of the profile untouched
assert h.axis_overrides(['coding=0.5']) == {2: 0.5}
assert h.axis_overrides(['economy=0', 'long-context=1']) == {7: 0.0, 5: 1.0}
for bad in ('nope=1', 'coding=x', 'coding=-1', 'coding'):
    try: h.axis_overrides([bad]); raise AssertionError('accepted ' + bad)
    except ValueError: pass
wax = tmp/'axis-weights.json'
wax.write_text(json.dumps({'version': 2, 'delta': 3.5, 'providers': ['nous'], 'aliases': {'small': {'floor': 25}, 'frontier': {'floor': 56}}}), encoding='utf-8')
def sel(*extra):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = h.main(['select', '--weights', str(wax), '--format', 'json', *extra])
    return rc, json.loads(buf.getvalue()) if rc == 0 else None
rc, base = sel(); assert rc == 0
rc, cheap = sel('--axis', 'economy=0.95')
assert cheap['profiles']['default']['frontier']['cost'] <= base['profiles']['default']['frontier']['cost'], (cheap['profiles']['default']['frontier'], base['profiles']['default']['frontier'])
assert all(cheap['profiles']['default'][t]['cost'] <= base['profiles']['default'][t]['cost'] for t in cheap['profiles']['default'] if cheap['profiles']['default'][t] and base['profiles']['default'].get(t)), 'economy=0.95 never picks something more expensive'
rc, coder = sel('--axis', 'coding=1', '--axis', 'economy=0')
assert rc == 0 and coder['profiles']['ada']['frontier']['name'] != cheap['profiles']['ada']['frontier']['name'], 'coding=1 must not give the economy pick'
assert coder['profiles']['default'] != cheap['profiles']['default'], 'coding=1 must change the default selection somewhere'
print('ok axis')

# --set: one staff key to elect for this run, no file written
assert h.staff_overrides(['team.review', 'note']) == ['team.review', 'note']
assert h.staff_overrides(['a', 'a']) == ['a'], 'a repeated key counts once'
for bad in ('a..b', 'a.b.c.d.e.f', '.a', 'a.', 'A.b'):
    try: h.staff_overrides([bad]); raise AssertionError('accepted ' + bad)
    except ValueError: pass
rc, spers = sel('--set', 'delegation', '--set', 'note')
assert rc == 0 and sorted(spers['staff']) == ['delegation', 'note'] and all(spers['staff'][k] and spers['staff'][k]['id'] for k in spers['staff']), spers.get('staff')
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = h.main(['select', '--weights', str(wax), '--format', 'hermes', '--set', 'delegation', '--set', 'team.x'])
frag = buf.getvalue()
assert rc == 0 and 'delegation:' in frag and '  model: ' in frag and '  provider: ' in frag and 'team:' in frag and '  x:' in frag, frag
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--profile', 'default', '--set', 'delegation'] + Hh)
assert code == 0 and 'delegation.model: (missing) -> ' in out, out
print('ok set')

wf = tmp/'revert-weights.json'; snap = tmp/'revert-weights.saved.json'
wf.write_text(json.dumps({'version': 2, 'profiles': {'ada': {'weights': [1, 0, 0, 0, 0, 0, 0, 0]}, 'bob': {'weights': [0, 1, 0, 0, 0, 0, 0, 0]}}, 'aux': {'vision': {'weights': [0, 0, 0, 0, 1, 0, 0, 0], 'sat': 40}}}))
rv = lambda *x: h.main(['revert', '--weights', str(wf), *x])
assert rv('--profile', 'ada') == 3 and rv() == 3
snap.write_text(json.dumps({'version': 2, 'profiles': {'ada': {'weights': [0, 0, 1, 0, 0, 0, 0, 0]}}, 'aux': {}}))
assert rv('--profile', 'ada', '--profile', 'bob', '--slot', 'vision') == 0
cur = json.loads(wf.read_text())
assert cur['profiles'] == {'ada': {'weights': [0, 0, 1, 0, 0, 0, 0, 0]}} and cur['aux'] == {}, cur
wf.write_text(json.dumps({'version': 2, 'profiles': {'ada': {'weights': [1, 0, 0, 0, 0, 0, 0, 0]}, 'bob': {'weights': [0, 1, 0, 0, 0, 0, 0, 0]}}, 'aux': {'vision': {'weights': [0, 0, 0, 0, 1, 0, 0, 0], 'sat': 40}}}))
assert rv() == 0 and json.loads(wf.read_text()) == {'version': 2, 'profiles': {'ada': {'weights': [0, 0, 1, 0, 0, 0, 0, 0]}}, 'aux': {}}
wf.write_text(json.dumps({'version': 2, 'staff': {'team.max': {'weights': [1, 0, 0, 0, 0, 0, 0, 0], 'sat': 40}, 'other': {'weights': [0, 1, 0, 0, 0, 0, 0, 0], 'sat': 40}}}))
snap.write_text(json.dumps({'version': 2, 'staff': {'team.max': {'weights': [0, 0, 1, 0, 0, 0, 0, 0], 'sat': 48}}}))
assert rv('--key', 'team.max', '--key', 'other') == 0
assert json.loads(wf.read_text())['staff'] == {'team.max': {'weights': [0, 0, 1, 0, 0, 0, 0, 0], 'sat': 48}}, 'a key of the snapshot is restored, a key it lacks is removed'
wf.write_text(json.dumps({'version': 2, 'staff': {'team.max': {'weights': [1, 0, 0, 0, 0, 0, 0, 0], 'sat': 40}, 'other': {'weights': [0, 1, 0, 0, 0, 0, 0, 0], 'sat': 40}}}))
assert rv() == 0 and json.loads(wf.read_text())['staff'] == {'team.max': {'weights': [0, 0, 1, 0, 0, 0, 0, 0], 'sat': 48}}, 'everything reverts the keys too'
print('ok revert')

from hermes_roster import llmstats
cats = h.catalog.pick_categories(['general', 'code', 'math', 'reasoning', 'agents', 'long_context', 'vision', 'tool_calling', 'healthcare', 'writing', 'other'])
assert cats == {'score': 'general', 'reas': 'reasoning', 'code': 'code', 'agents': 'agents', 'math': 'math', 'writing': 'writing', 'vision': 'vision', 'tools': 'tool_calling', 'longctx': 'long_context', 'health': 'healthcare'}, cats
HIST = {'alpha': {'general': 60.5, 'code': 55, 'search': 9}, 'beta': {'general': 50}, 'delta': {'code': 30}, 'gamma': {'general': 41.5}}
asked = []
def fake_get(path, key, **q):
    asked.append((path, key, q))
    if path == '/account': return {'usage': {'remaining': 100}}
    if path == '/rankings':
        c = q.get('category')
        return {'models': [{'model_name': 'Alpha', 'model_id': 'alpha', 'score': 129.8, 'conservative_rating': 60.5 if c == 'general' else None},
                           {'model_name': 'Beta', 'model_id': 'beta', 'score': 0.7, 'conservative_rating': 50 if c == 'general' else None}]}
    if path == '/models': return {'models': [{'id': 'gamma', 'name': 'Gamma'}, {'id': 'delta', 'name': 'Delta'}], 'next_cursor': None} if q.get('cursor') else {'models': [{'id': 'alpha', 'name': 'Alpha'}], 'next_cursor': 'c2'}
    mid = path.split('/')[2]
    return {'points': [{'date': '2026-12-14', 'category_id': c, 'payload': {'conservative_rating': 1}} for c in HIST[mid]] + [{'date': '2026-12-15', 'category_id': c, 'payload': {'conservative_rating': v, 'benchmarks_evaluated': 7}} for c, v in HIST[mid].items()]}
old_get, llmstats.get = llmstats.get, fake_get
try:
    old_text = 'name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health\nAlpha|1|2|3|4|5|6|7|8|9|10|11|12|13\nGamma|40|||||||||||||\nOnlyOld|33||||||||||||\n'
    text, log = llmstats.refresh_scores('k', old_text)
    doc = json.loads(text); ms = {m['name']: m for m in doc['models']}
    assert doc['schema'] == 1 and re.fullmatch(r'\d{4}-\d\d-\d\d', doc['fetched_at']) and [m['name'] for m in doc['models']] == ['Alpha', 'Beta', 'Gamma', 'OnlyOld'], doc
    assert ms['Alpha']['id'] == 'alpha' and ms['Alpha']['ratings'] == {'agents': 4, 'code': 55, 'finance': 11, 'general': 60.5, 'healthcare': 13, 'legal': 12, 'long_context': 10, 'math': 5, 'reasoning': 2, 'search': 9, 'tool_calling': 9, 'vision': 8, 'writing': 7}, ms['Alpha']
    assert ms['Alpha']['evaluated']['general'] == 7 and ms['Beta']['ratings'] == {'general': 50} and ms['Gamma']['ratings']['general'] == 41.5 and ms['OnlyOld']['id'] is None and ms['OnlyOld']['ratings'] == {'general': 33}, ms
    row = h.catalog.json_scores(doc)['alpha']
    assert (row['score'], row['reas'], row['code'], row['tools'], row['health'], row['longctx']) == (60.5, 2, 55, 9, 13, 10), row
    again, log2 = llmstats.refresh_scores('k', text, today='2030-01-01')
    assert again == text and 'no change' in log2, log2
    n_hist = len([a for a in asked if a[0].endswith('/history')])
    llmstats.refresh_scores('k', text, max_age=3)
    assert len([a for a in asked if a[0].endswith('/history')]) == n_hist, 'a model read today was read again inside max_age'
    llmstats.refresh_scores('k', text, max_age=0)
    assert len([a for a in asked if a[0].endswith('/history')]) > n_hist, 'max_age=0 did not read the models again'
    assert 'unknown to the API' in log and 'OnlyOld' in log, log
    hist = [a for a in asked if a[0] == '/models/gamma/history']
    pages = [a[2] for a in asked if a[0] == '/models']
    assert hist and hist[-1][2]['kind'] == 'ranking' and 'from' in hist[-1][2] and pages[:2] == [{'limit': 200}, {'limit': 200, 'cursor': 'c2'}] and all(a[1] == 'k' for a in asked), asked
    assert [(a[2].get('category')) for a in asked if a[0] == '/rankings'][-2:] == ['general', 'general'], 'the ranking was not read once per refresh'
    try: llmstats.refresh_scores(None, ''); raise SystemExit('no key accepted')
    except RuntimeError as e: assert 'LLMSTATS_API_KEY' in str(e)
    llmstats.get = lambda path, key, **q: {'usage': {'remaining': 2}} if path == '/account' else fake_get(path, key, **q)
    try: llmstats.refresh_scores('k', old_text); raise SystemExit('quota ignored')
    except RuntimeError as e: assert 'quota' in str(e), e
    llmstats.get = fake_get
    sf = tmp/'llmstats.json'; sf.write_text(old_text, encoding='utf-8')
    os.environ['LLMSTATS_API_KEY'] = 'k'
    assert h.main(['refresh-scores', '--scores', str(sf)]) == 0 and sf.read_text(encoding='utf-8') == text and sf.with_name('llmstats.json.bak').read_text(encoding='utf-8') == old_text
    n_hist = len([a for a in asked if a[0].endswith('/history')])
    assert h.main(['refresh-scores', '--scores', str(sf), '--all']) == 0
    assert len([a for a in asked if a[0].endswith('/history')]) > n_hist, '--all did not read the models again'
    del os.environ['LLMSTATS_API_KEY']; real_env, store.load_env = store.load_env, lambda p: None
    try:
        with contextlib.redirect_stderr(io.StringIO()): assert h.main(['refresh-scores', '--scores', str(sf)]) == 1 and sf.read_text(encoding='utf-8') == text
    finally: store.load_env = real_env
finally: llmstats.get = old_get
envf = tmp/'.env'; envf.write_text('# c\nLLMSTATS_TEST_A=one\nexport LLMSTATS_TEST_B="two"\nLLMSTATS_TEST_C=\n', encoding='utf-8')
os.environ['LLMSTATS_TEST_A'] = 'kept'
store.load_env(envf); store.load_env(tmp/'nope.env')
assert (os.environ['LLMSTATS_TEST_A'], os.environ['LLMSTATS_TEST_B'], os.environ['LLMSTATS_TEST_C']) == ('kept', 'two', ''), os.environ['LLMSTATS_TEST_B']
print('ok llmstats')
store.backup_dir = _real_backup_dir
store.ensure_layout = _real_ensure_layout