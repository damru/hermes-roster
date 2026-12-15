"""CLI test without touching Hermes: simulated execution (fake run) + dry-run."""
import argparse, io, json, re, sys, tempfile, contextlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
import roster as h

tmp = Path(tempfile.mkdtemp()); h.WEIGHTS = tmp/'absent-weights.json'; cfgp = tmp/'config.yaml'; cfgp.write_text('model: {default: x}\n')
calls = []
class R:  # fake subprocess
    def __init__(s, out='', code=0): s.stdout, s.stderr, s.returncode = out, '', code
def fake(cmd, **kw):
    calls.append(cmd)
    return R(str(cfgp)) if cmd[-1] == 'path' else R()
def run(argv, runner=fake, exe='X.exe'):
    old = h.find_hermes; h.find_hermes = lambda e=None: exe
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sys.argv = ['roster.py'] + argv
            code = patched_main(runner)
        return code, buf.getvalue()
    finally: h.find_hermes = old
def patched_main(runner):
    orig = h.cmd_update
    h.cmd_update = lambda a, run=runner: orig(a, run)
    try: return h.main()
    finally: h.cmd_update = orig
live = str(tmp/'live.json')
home = tmp/'home'; (home/'profiles'/'ada').mkdir(parents=True); (home/'profiles'/'newbie').mkdir(); (home/'profiles'/'Bad Name').mkdir()
(home/'config.yaml').write_text('x: 1\n'); (home/'SOUL.md').write_text('# Title\n\nDefault agent.\n\nSuite.')
(home/'profiles'/'ada'/'profile.yaml').write_text('description: "Dev and infra"\n'); (home/'profiles'/'newbie'/'SOUL.md').write_text('I am a new profile.')
H = ['--hermes-home', str(home)]
found = h.discover_profiles(h.hermes_root(str(home)))
assert [p['name'] for p in found] == ['default', 'ada', 'newbie'], found
assert [p['description'] for p in found] == ['Default agent.', 'Dev and infra', 'I am a new profile.'], found
code, out = run(['profiles', '--out', str(tmp/'p.json')] + H); assert code == 0 and json.loads((tmp/'p.json').read_text(encoding='utf-8'))['hermes_profiles'][1]['name'] == 'ada', out
# 1. default: live only, no hermes call
calls.clear(); code, out = run(['update', '--live-file', live] + H); assert code == 0 and not calls and Path(live).exists(), (code, out, calls)
d = json.loads(Path(live).read_text(encoding='utf-8')); assert d['selection']['profiles']['ada']['free']['name'] and d['selection']['auxiliary']['mcp']
# 2. --apply --dry-run: plan, no set
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--profile', 'ada']); assert code == 0 and not calls and 'model_aliases.deep.model' in out and 'web_extract' not in out, out
# 3. --apply: path (backup) then set
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--profile', 'ada']); assert code == 0, out
sets = [c for c in calls if c[-4:-3] == ['set'] or 'set' in c]; assert calls[0][-1] == 'path' and '-p' in calls[0] and len(sets) == 2*5+3*18, (len(sets), calls[:3])
assert list(tmp.glob('config.yaml.roster.bak-*')), 'backup missing'
assert (tmp/'absent-weights.saved.json').is_file()
ticks = []
steps = [('default', 'a.%d' % i, 'v') for i in range(4)] + [('ada', 'b.%d' % i, 'v') for i in range(4)]
calls.clear(); h.apply_to_hermes('X.exe', steps, ['default', 'ada'], fake, None, lambda d, t: ticks.append((d, t)))
assert sorted(ticks) == [(i, 8) for i in range(1, 9)], ticks
order = [c[-2] for c in calls if 'set' in c and '-p' not in c]; assert order == ['a.%d' % i for i in range(4)], order
batches, ticks = [], []
def batch_run(cmd, **kw):
    if cmd[0] == 'PY': batches.append((kw['env']['HERMES_HOME'], json.loads(kw['input']))); return R(code=batch_code[0])
    return fake(cmd, **kw)
batch_code = [0]
calls.clear(); h.apply_to_hermes('X.exe', steps, ['default', 'ada'], batch_run, None, lambda d, t: ticks.append((d, t)), py='PY')
assert len(batches) == 2 and not [c for c in calls if 'set' in c] and {tuple(k for k, _ in b) for _, b in batches} == {('a.0', 'a.1', 'a.2', 'a.3'), ('b.0', 'b.1', 'b.2', 'b.3')} and max(ticks) == (8, 8), (batches, ticks)
batches.clear(); batch_code[0] = 1; calls.clear()
h.apply_to_hermes('X.exe', steps, ['default'], batch_run, None, None, py='PY')
assert len(batches) == 1 and len([c for c in calls if 'set' in c]) == 4, calls
# 3b. --all: every detected profile
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--all'] + H); assert code == 0 and 'profiles: default, ada, newbie' in out and 'model_aliases.deep.model' in out, out
_, res = h.load(argparse.Namespace(weights=None, data=None, delta=None, provider=None))
old = h.find_hermes; h.find_hermes = lambda e=None: 'X.exe'
try: r = h.apply_selection(res, ['default'], dry_run=False, run=fake)
finally: h.find_hermes = old
assert r['applied'] and len(r['files']) == 1 and r['files'][0]['profile'] == 'default' and r['files'][0]['changes'] == r['changed'] and Path(r['files'][0]['backup']).is_file(), r['files']
h.WEIGHTS.write_text('{"version": 2, "delta": 2}', encoding='utf-8')
_, res = h.load(argparse.Namespace(weights=None, data=None, delta=None, provider=None)); assert res['delta'] == 2, res['delta']
h.WEIGHTS.unlink()
# 4. hermes missing: code 3, nothing written
calls.clear(); code, out = run(['update', '--live-file', live, '--apply'], exe=None); assert code == 3 and not calls
# 5. a set fails: code 5
def failing(cmd, **kw): return R(str(cfgp)) if cmd[-1] == 'path' else R('', 1)
code, out = run(['update', '--live-file', live, '--apply'], runner=failing); assert code == 5, out
print('ok')

import argparse, roster as H
ns = argparse.Namespace(weights=None, data=None, delta=None, provider=['openrouter'])
_, r = H.load(ns)
assert all(v == 'openrouter' for _, k, v in H.plan(r, ['default']) if k.endswith('.provider'))
_, r2 = H.load(argparse.Namespace(weights=None, data=None, delta=None, provider=['all']))
prov2 = {v for _, k, v in H.plan(r2, ['default']) if k.endswith('.provider')}
assert prov2 <= {'nous', 'openrouter'} and r2['profiles']['default']['small']['src'] in prov2
assert H.main(['refresh', '--provider', 'openrouter', '--catalog-file', str(ROOT/'data'/'openrouter.json'), '--out', str(ROOT/'data'/'_t.json')]) == 0
(ROOT/'data'/'_t.json').unlink(); print('ok provider')
import shutil, catalog
real = {k: json.loads((ROOT/'data'/f).read_text(encoding='utf-8')) for k, f in (('nous', 'nous.json'), ('openrouter', 'openrouter.json'))}
sandbox = Path(tempfile.mkdtemp()); shutil.copy(ROOT/'data'/'data.json', sandbox/'data.json')
fetched, old_data, old_fetch = [], H.DATA, catalog.fetch
H.DATA = sandbox
catalog.fetch = lambda provider, key=None, timeout=60: fetched.append(provider) or real[provider]
try:
    scores = str(ROOT/'data'/'llmstats.txt')
    assert H.main(['refresh', '--scores', scores, '--out', str(sandbox/'x.json')]) == 2 and not fetched
    assert H.main(['refresh', '--scores', scores, '--catalog-file', str(sandbox/'x.json')]) == 2 and not fetched
    assert H.main(['refresh', '--scores', scores]) == 0 and sorted(fetched) == ['nous', 'openrouter'], fetched
    assert (sandbox/'data.json').stat().st_size > 0 and json.loads((sandbox/'data-openrouter.json').read_text(encoding='utf-8'))['provider'] == 'openrouter'
    assert re.fullmatch(r'\d{4}-\d\d-\d\d', json.loads((sandbox/'data.json').read_text(encoding='utf-8'))['fetched_at'])
finally: H.DATA, catalog.fetch = old_data, old_fetch
print('ok refresh all')

pf, lf = h.PIDFILE, h.LOGFILE
h.PIDFILE, h.LOGFILE = tmp/'serve.json', tmp/'serve.log'
class P:
    pid = 4242
    def poll(s): return None
    def terminate(s): pass
spawned, killed = [], []
args = argparse.Namespace(port=9911, weights=None, hermes_home=None)
assert h.start_background(args, popen=lambda cmd, **kw: spawned.append(cmd) or P(), up=lambda port: True) == 0 and spawned[0][-3:] == ['serve', '--port', '9911'] and json.loads(h.PIDFILE.read_text()) == {'pid': 4242, 'port': 9911}
assert h.start_background(args, popen=lambda *a, **k: 1/0, up=lambda port: True) == 0 and len(spawned) == 1
class Dead(P):
    def poll(s): return 1
h.PIDFILE.unlink()
assert h.start_background(argparse.Namespace(port=9912, weights=None, hermes_home=None), popen=lambda cmd, **kw: Dead(), up=lambda port: False, wait=.3) == 1 and not h.PIDFILE.exists()
h.PIDFILE.write_text(json.dumps({'pid': 4242, 'port': 9911}))
assert h.cmd_stop(None, kill=lambda pid, sig: killed.append(pid), up=lambda port: False) == 0 and not killed and not h.PIDFILE.exists()
h.PIDFILE.write_text(json.dumps({'pid': 4242, 'port': 9911}))
assert h.cmd_stop(None, kill=lambda pid, sig: killed.append(pid), up=lambda port: True) == 0 and killed == [4242] and not h.PIDFILE.exists()
assert h.cmd_stop(None) == 0
h.PIDFILE, h.LOGFILE = pf, lf
print('ok background')

seen = {}
real_run, h.subprocess.run = h.subprocess.run, lambda cmd, **kw: seen.update(kw) or R()
try: h.run_quiet(['x'], capture_output=True)
finally: h.subprocess.run = real_run
assert ('creationflags' in seen) == (h.os.name == 'nt') and seen.get('capture_output'), seen
print('ok quiet run')

fakepy = tmp/'vpy.exe'; fakepy.write_bytes(b'x')
win = tmp/'hermes-win.exe'; win.write_bytes(b'MZ\x90' + b'\x00'*50 + b'#!' + str(fakepy).encode() + b'PK\x03\x04zipdata')
posix = tmp/'hermes-posix'; posix.write_text('#!' + str(fakepy) + '\nimport sys\n')
viaenv = tmp/'hermes-env'; viaenv.write_text('#!/usr/bin/env python3\nimport sys\n')
assert h.launcher_python(win) == str(fakepy) and h.launcher_python(posix) == str(fakepy) and h.launcher_python(viaenv) is None and h.launcher_python(tmp/'nope') is None
h.PYTHONS.clear(); probe = []
ok = lambda cmd, **kw: probe.append(cmd) or R()
assert h.hermes_python(win, ok) == str(fakepy) and probe == [[str(fakepy), '-c', 'import hermes_cli.config']]
h.PYTHONS.clear(); assert h.hermes_python(win, lambda cmd, **kw: R(code=1)) is None
h.PYTHONS.clear(); assert h.hermes_python(viaenv, ok) is None
print('ok hermes python')

assert h.same('a', 'a') and not h.same('a', 'b') and not h.same(None, 'a') and h.same([{'p': 'x'}], '[{"p": "x"}]') and not h.same([{'p': 'x'}], '[{"p": "y"}]') and not h.same([1], 'not json')
assert h.read_current('PY', {'default': {'path': 'p', 'keys': ['a.b']}}, lambda cmd, **kw: R('noise\n{"default": {"a.b": 1}}\n')) == {'default': {'a.b': 1}}
assert h.read_current('PY', {}, lambda cmd, **kw: R('', 1)) is None and h.read_current('PY', {}, lambda cmd, **kw: R('not json')) is None
print('ok current values')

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
print('ok revert')

