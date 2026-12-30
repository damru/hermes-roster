"""Tests the `roster serve` API without a socket: routes, validation and weights saving."""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))
from hermes_roster import hermes, server, store
import support
support.use_fixture_data()

tmp = Path(tempfile.mkdtemp())
page = tmp/'page.html'; page.write_text('<html>ok</html>', encoding='utf-8')
api = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [{'name': 'default', 'description': ''}], 'aux': []}, store.pick_providers, tmp/'w.json', page)


def call(method, path, body=None):
    st, ct, data = api.handle(method, path, json.dumps(body).encode() if body is not None else b'')
    return st, (json.loads(data) if ct == 'application/json' else data.decode())


ALIASES = {'list': [{'id': 'small', 'floor': 25}, {'id': 'big', 'floor': 50}], 'free': False}
BASE = {'providers': ['nous'], 'delta': 3.5, 'aliases': ALIASES, 'custom': {}, 'aux': ['vision'], 'edit': {'k': 'p', 'id': 'default'}, 'pr': 'default'}
assert call('GET', '/') == (200, '<html>ok</html>')
assert call('GET', '/nope')[0] == 404
st, s = call('GET', '/api/state'); assert s['scores_key'] is False, 'no key given to the API: the page must show the onboarding pointer'
assert st == 200 and s['saved'] is None and s['providers'] == list(server.PROVIDERS) and [k for k, i in s['provider_info'].items() if i['ready']] == ['nous', 'openrouter'] and s['constants'] == {'cost_floor': 0.1, 'cost_ceil': 60.0}
st, b = call('POST', '/api/bundle', BASE)
assert st == 200 and b['order'] == ['small', 'big'] and set(b['profiles']['ada']) == {'small', 'big'} and list(b['aux']) == ['vision'], b.get('error')
assert len(b['qpr']) == len(b['models']) and 'free' not in b['config']['aliases'] and b['edit']['lam_default'] > 0
st, b2 = call('POST', '/api/bundle', {**BASE, 'have': b['models_key']}); assert st == 200 and 'models' not in b2
st, b3 = call('POST', '/api/bundle', {**BASE, 'custom': {'p:ada': [.1, .1, 0, .1, 0, 0, 0, .7]}}); assert st == 200 and b3['config']['profiles']['ada']['weights'][-1] == .7
assert call('POST', '/api/bundle', {**BASE, 'providers': ['zz']})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'custom': {'p:ada': [1, 2]}})[0] == 400
st, bp = call('POST', '/api/bundle', {**BASE, 'staff': ['delegation']})
assert st == 200 and set(bp['config']['staff']['delegation']) == {'weights', 'sat'} and bp['config']['staff']['delegation']['sat'] == 40 and len(bp['config']['staff']['delegation']['weights']) == 8, bp.get('error')
assert bp['staff']['delegation'] and bp['staff']['delegation']['mi'] is not None, bp.get('error')
assert call('POST', '/api/bundle', {**BASE, 'staff': ['a.b', 'a']})[0] == 400, 'a key cannot extend another'
assert call('POST', '/api/bundle', {**BASE, 'staff': ['a.b.c.d.e.f']})[0] == 400, 'five segments at most'
assert call('POST', '/api/bundle', {**BASE, 'staff': 'nope'})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'staff': ['a'], 'custom': {'e:a': [1, 2]}})[0] == 400
st, rp = call('POST', '/api/config', {'config': {**b['config'], 'staff': {'team.max': {}}}})
assert st == 200 and rp['staff'] == ['team.max'], rp.get('error')
assert call('POST', '/api/bundle', {**BASE, 'staff': ['delegation'], 'edit': {'k': 'e', 'id': 'delegation'}})[0] == 200
assert call('POST', '/api/bundle', {**BASE, 'staff': ['delegation'], 'edit': {'k': 'e', 'id': 'absent'}})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'edit': {'k': 'a', 'id': 'absent'}})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'hermes_profiles': [{'name': 'Bad Name'}]})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'aliases': {'list': [{'id': 'a', 'floor': 20}, {'id': 'b', 'floor': 20}], 'free': True}})[0] == 400
assert api.handle('POST', '/api/bundle', b'[1]')[0] == 400
st, bf = call('POST', '/api/bundle', {**BASE, 'providers': ['nous', 'openrouter'], 'free_only': ['openrouter']})
assert st == 200 and bf['config']['free_only'] == ['openrouter'] and all(m['free'] or m['src'] != 'openrouter' for m in bf['models']), bf.get('error')
assert bf['models_key'] != b['models_key'] and call('POST', '/api/bundle', {**BASE, 'providers': ['nous', 'openrouter'], 'free_only': ['zz']})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'providers': ['nous'], 'free_only': ['openrouter']})[1]['config']['free_only'] == [], 'a free_only outside the active providers is dropped'
st, rf = call('POST', '/api/config', {'config': {**b['config'], 'providers': ['nous', 'openrouter'], 'free_only': ['openrouter']}})
assert st == 200 and rf['free_only'] == ['openrouter'], rf.get('error')
st, r = call('POST', '/api/config', {'config': {'version': 1, 'profiles': {'ada': {'weights': [.5, .2, .1, .2]}}}}); assert st == 200 and r['custom']['p:ada'][3] == .1 and r['aliases']['free']
assert call('POST', '/api/config', {'config': {'version': 9}})[0] == 400
assert call('POST', '/api/save', {'config': b['config']})[0] == 200 and json.loads((tmp/'w.json').read_text(encoding='utf-8')) == b['config']
assert call('GET', '/api/state')[1]['saved'] == b['config']
assert call('POST', '/api/save', {'config': {'version': 2, 'delta': 99}})[0] == 400
assert call('POST', '/api/apply', {'config': b['config']})[0] == 404
seen = []
def fake_apply(res, profiles, dry, progress=None):
    seen.append((sorted(res['profiles']), profiles, dry))
    if profiles == ['boom']: raise hermes.ApplyError('hermes CLI not found', 3)
    return {'hermes': 'h', 'rows': [], 'changed': 0, 'applied': not dry}
api2 = server.Api(store.merged_data, lambda: {'detected': True, 'profiles': [{'name': 'default', 'description': ''}, {'name': 'ada', 'description': ''}], 'aux': []}, store.pick_providers, tmp/'w2.json', page, fake_apply)
def call2(body): st, ct, data = api2.handle('POST', '/api/apply', json.dumps(body).encode()); return st, json.loads(data)
assert call2({'config': b['config']})[0] == 200 and seen[-1][1:] == (['default', 'ada'], True)
st, j = call2({'config': b['config'], 'profiles': ['ada'], 'dry_run': False}); assert st == 200 and 'job' in j
import time
for _ in range(100):
    js = api2.jobs[j['job']]
    if js['status'] != 'running': break
    time.sleep(.02)
assert js['status'] == 'done' and js['result']['applied'] and seen[-1][1:] == (['ada'], False), js
assert json.loads((tmp/'w2.saved.json').read_text(encoding='utf-8')) == b['config'] and json.loads(api2.handle('GET', '/api/state')[2])['applied'] == b['config']
assert api2.handle('GET', '/api/job/' + j['job'])[0] == 200 and api2.handle('GET', '/api/job/nope')[0] == 404
assert call2({'config': b['config'], 'dry_run': 0})[0] == 200 and seen[-1][2] is True
assert call2({'config': b['config'], 'profiles': ['Bad Name']})[0] == 400
st, j = call2({'config': b['config'], 'profiles': ['boom'], 'dry_run': False})
for _ in range(100):
    js = api2.jobs[j['job']]
    if js['status'] != 'running': break
    time.sleep(.02)
assert js['status'] == 'failed' and js['error'] == 'hermes CLI not found', js
assert json.loads((tmp/'w2.saved.json').read_text(encoding='utf-8')) == b['config']
assert json.loads(api.handle('GET', '/api/state')[2])['applied'] is None
assert call2({})[0] == 400
assert call('POST', '/api/remove', {'type': 'alias', 'name': 'x'})[0] == 404
assert call('POST', '/api/refresh', {'providers': ['nous']})[0] == 404
refreshed = []
api4 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w4.json', page, None, None, lambda names: refreshed.append(names) or 'done')
for bad in ({}, {'providers': []}, {'providers': ['nope']}, {'providers': 'nous'}): assert api4.handle('POST', '/api/refresh', json.dumps(bad).encode())[0] == 400, bad
st, ct, data = api4.handle('POST', '/api/refresh', json.dumps({'providers': ['nous']}).encode()); r = json.loads(data)
assert st == 200 and r['ok'] and r['out'] == 'done' and refreshed == [['nous']] and r['provider_info']['nous']['ready'] and not r['provider_info']['anthropic']['ready'], r
assert call('POST', '/api/refresh-scores', {})[0] == 404
api5 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w5.json', page, None, None, None, lambda: 'scores done')
st, ct, data = api5.handle('POST', '/api/refresh-scores', b'{}'); r = json.loads(data)
assert st == 200 and r['ok'] and r['out'] == 'scores done' and 'provider_info' in r, r
removed = []
api3 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w3.json', page, None, lambda doc: removed.append(doc) or {'ok': True, 'out': ''})
st, ct, data = api3.handle('POST', '/api/remove', json.dumps({'type': 'alias', 'name': 'x', 'all': True}).encode()); assert st == 200 and json.loads(data)['ok'] and removed == [{'type': 'alias', 'name': 'x', 'all': True}]
assert api3.handle('GET', '/api/snapshot')[0] == 200 and not json.loads(api3.handle('GET', '/api/snapshot')[2])['ok']

# Autopilot: off by default, its period validated, driven through a daemon, and a pass that writes once then skips an unchanged selection.
import time
from hermes_roster import autopilot
assert call('GET', '/api/state')[1]['autopilot']['enabled'] is False
assert call('POST', '/api/autopilot', {'minutes': 5})[0] == 400
assert call('POST', '/api/autopilot', {'minutes': 2000})[0] == 400
assert call('POST', '/api/autopilot', {'profiles': ['Bad Name']})[0] == 400
assert call('POST', '/api/autopilot', {'enabled': True})[0] == 404, 'a server without the daemon handler cannot enable the mode'
assert call('POST', '/api/autopilot', {'minutes': 20, 'enabled': False})[0] == 200
seen_daemon, wrote, pulled = [], [], []
api6 = server.Api(store.merged_data, lambda: {'detected': True, 'profiles': [{'name': 'default', 'description': ''}, {'name': 'ada', 'description': ''}], 'aux': []}, store.pick_providers, tmp/'w6.json', page,
                  lambda res, profs, dry: wrote.append((profs, dry)), None, lambda names: pulled.append(list(names)), None,
                  lambda action: (seen_daemon.append(action), True, action)[1:])
(tmp/'w6.json').write_text(json.dumps(b['config']), encoding='utf-8')
st, _ct, s6 = api6.handle('POST', '/api/autopilot', json.dumps({'enabled': True, 'minutes': 15, 'profiles': ['default']}).encode())
s6 = json.loads(s6); assert st == 200 and s6['autopilot']['enabled'] and s6['autopilot']['minutes'] == 15 and seen_daemon == ['start'], (st, s6, seen_daemon)
assert s6['autopilot']['last_run'] is None and s6['autopilot']['next_run'] < time.time(), 'an apply restarts the schedule: the first pass is due at once'
assert api6.handle('POST', '/api/autopilot', json.dumps({'enabled': True, 'profiles': ['zz-test']}).encode())[0] == 400, 'an unknown profile is refused at apply time'
st, _ct, body = api6.handle('POST', '/api/autopilot', json.dumps({'enabled': False}).encode())
assert st == 200 and seen_daemon == ['start', 'stop'], seen_daemon
st, _ct, body = api6.handle('POST', '/api/autopilot', b'{"minutes": 60}')
assert st == 200 and json.loads(body)['autopilot']['minutes'] == 60 and seen_daemon == ['start', 'stop'], (st, body, seen_daemon)
sp = api6.autopilot_path
ap = autopilot.read(sp); ap['enabled'] = True; autopilot.write(sp, ap)
sel = lambda cfg, names: server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w6.json', page).engine_for(names, []).run_selection({**cfg, 'providers': names})
ap = autopilot.pass_once(sp, tmp/'w6.json', lambda names: pulled.append(list(names)), sel, lambda res, profs: wrote.append((profs, False)))
assert pulled and wrote == [(['default'], False)] and ap['last_result'].startswith(time.strftime('%Y-%m-%d')), (pulled, wrote, ap['last_result'])
ap2 = autopilot.pass_once(sp, tmp/'w6.json', lambda names: None, sel, lambda res, profs: wrote.append((profs, False)))
assert len(wrote) == 1 and 'unchanged' in ap2['last_result'], (wrote, ap2['last_result'])
staffed = lambda key: lambda cfg, names: {'aliases': [], 'profiles': {}, 'auxiliary': {}, 'staff': {key: {'id': 'm'}}}
for key in ('delegation', 'cron'): autopilot.pass_once(sp, tmp/'w6.json', lambda names: None, staffed(key), lambda res, profs: wrote.append(key))
assert wrote[1:] == ['delegation', 'cron'], 'a change of the staff keys alone must be written'
assert autopilot.tick(sp, tmp/'w6.json', lambda n: None, sel, lambda r, p: None) is None, 'a tick before the period must not run'
assert autopilot.read(sp)['next_run'] > time.time()
# the scores refresh rides on its own interval, not on every pass
calls = []
st_sc = autopilot.read(sp); st_sc['last_scores'] = None; autopilot.write(sp, st_sc)
ap3 = autopilot.pass_once(sp, tmp/'w6.json', lambda n: None, sel, lambda r, p: None, refresh_scores=lambda: calls.append(time.time()) or 'scores refreshed')
assert len(calls) == 1 and 'scores refreshed' in ap3['last_result'], ap3['last_result']
assert autopilot.read(sp)['last_scores'], 'the refresh time must be recorded'
ap4 = autopilot.pass_once(sp, tmp/'w6.json', lambda n: None, sel, lambda r, p: None, refresh_scores=lambda: calls.append(time.time()) or 'scores refreshed')
assert len(calls) == 1 and 'scores refreshed' not in ap4['last_result'], 'a second pass inside the interval must not refresh'
st_sc = autopilot.read(sp); st_sc['scores_every'] = 0; autopilot.write(sp, st_sc)
autopilot.pass_once(sp, tmp/'w6.json', lambda n: None, sel, lambda r, p: None, refresh_scores=lambda: calls.append(time.time()) or 'scores refreshed')
assert len(calls) == 1, 'scores_every 0 disables the refresh'
st_sc = autopilot.read(sp); st_sc['scores_every'] = 86400; st_sc['last_scores'] = None; autopilot.write(sp, st_sc)
def boom(): raise RuntimeError('quota: 1 call left')
ap5 = autopilot.pass_once(sp, tmp/'w6.json', lambda n: None, sel, lambda r, p: None, refresh_scores=boom)
assert 'scores not refreshed: quota' in ap5['last_result'], ap5['last_result']
assert not autopilot.read(sp).get('last_scores'), 'a failed refresh must not record a time: the next pass retries it'
print('ok autopilot-scores')
# a rebuild or a scores refresh must invalidate the page's model cache
st1, b1 = call('POST', '/api/bundle', BASE)
assert b1['models'] and 'models_key' in b1, list(b1)
st2, b2 = call('POST', '/api/bundle', dict(BASE, have=b1['models_key']))
assert 'models' not in b2, 'unchanged files must keep the cache'
f = store.data_path('nous'); before = f.stat().st_mtime_ns
f.touch(); import os; os.utime(f, ns=(before + 10**9, before + 10**9))
st3, b3 = call('POST', '/api/bundle', dict(BASE, have=b1['models_key']))
assert b3.get('models') and b3['models_key'] != b1['models_key'], 'a rebuilt file must reach the page'
print('ok cache-bundle')
# a long refresh must not freeze the page, and two refreshes must never run at once
import threading, time, urllib.request, urllib.error
slow = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w7.json', page, None, None, None, lambda: (time.sleep(1.5), 'scores done')[1])
slow.hosts = None
httpd = server.QuietServer(('127.0.0.1', 0), server.make_handler(slow))
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{httpd.server_address[1]}'
def post(path):
    req = urllib.request.Request(base + path, data=b'{}', headers={'Content-Type': 'application/json'})
    try: return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as e: return e.code
box = {}
th = threading.Thread(target=lambda: box.update(first=post('/api/refresh-scores'))); th.start()
time.sleep(0.35)
t0 = time.time(); state_code = urllib.request.urlopen(base + '/api/state', timeout=5).status; dt = time.time() - t0
second = post('/api/refresh-scores'); th.join()
assert box['first'] == 200 and state_code == 200, (box, state_code)
assert dt < 0.5, f'the page waited {dt:.2f}s for the refresh'
assert second == 409, f'a second refresh started while the first run (status {second})'
httpd.shutdown(); httpd.server_close()
print('ok refresh non-blocking')
api7 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w8.json', page, scores_key=lambda: True)
st7, s7 = api7.handle('GET', '/api/state')[0], json.loads(api7.handle('GET', '/api/state')[2])
assert st7 == 200 and s7['scores_key'] is True, 'a configured key must hide the onboarding pointer'
print('ok scores onboarding')
# the key the page submits is stored, never echoed, and validated
from hermes_roster.store import set_env_var
envf = tmp/'envtest'
set_env_var(envf, 'LLMSTATS_API_KEY', 'first-value-123')
set_env_var(envf, 'OTHER', 'kept')
set_env_var(envf, 'LLMSTATS_API_KEY', 'second-value-456')
env_txt = envf.read_text()
assert 'LLMSTATS_API_KEY=second-value-456' in env_txt and 'first-value-123' not in env_txt, env_txt
assert 'OTHER=kept' in env_txt, 'the other lines must survive'
assert os.name == 'nt' or oct(envf.stat().st_mode)[-3:] == '600', oct(envf.stat().st_mode)
got = []
api8 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w9.json', page, scores_key=lambda: True, key_save=lambda doc: got.append(doc['key']))
code8, _, body8 = api8.handle('POST', '/api/scores-key', b'{"key":"abc12345xyz"}')
assert code8 == 200 and got == ['abc12345xyz'] and json.loads(body8) == {'ok': True, 'scores_key': True}, (code8, got, body8)
assert b'abc12345xyz' not in body8, 'the key must never come back in the response'
api9 = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp/'w9.json', page, key_save=lambda doc: (_ for _ in ()).throw(ValueError('key: a single token of 8 to 200 characters expected')))
code9, _, body9 = api9.handle('POST', '/api/scores-key', b'{"key":"x"}')
assert code9 == 400 and b'8 to 200' in body9, (code9, body9)
print('ok scores key')
print('ok api')