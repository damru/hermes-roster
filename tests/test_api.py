"""Tests the page's API: routes, validation, jobs, weights saving, and the autopilot it configures."""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))
from hermes_roster import api as server, hermes, store
import support
support.use_fixture_data()

tmp = Path(tempfile.mkdtemp())
store.env_file = lambda: tmp/'.env'
os.environ.pop('LLMSTATS_API_KEY', None)
api = server.Api(tmp/'w.json', support.ops(['default']))


def call(method, path, body=None):
    return api.handle(method, path, body)


def finished(api, reply):
    """The job a POST started, once it is over."""
    assert reply[0] == 200, reply
    for _ in range(250):
        job = api.handle('GET', '/api/job/' + reply[1]['job'])[1]
        if job['status'] != 'running': return job
        time.sleep(.02)
    raise AssertionError('the job never ended')


ALIASES = {'list': [{'id': 'small', 'floor': 25}, {'id': 'big', 'floor': 50}], 'free': False}
BASE = {'providers': ['nous'], 'delta': 3.5, 'aliases': ALIASES, 'custom': {}, 'aux': ['vision'], 'edit': {'k': 'p', 'id': 'default'}, 'pr': 'default'}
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
assert api.handle('POST', '/api/bundle', [1])[0] == 400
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
seen = []
def fake_apply(res, profiles, dry, progress=None):
    seen.append((sorted(res['profiles']), profiles, dry))
    if profiles == ['boom']: raise hermes.ApplyError('hermes CLI not found', 3)
    return {'hermes': 'h', 'rows': [], 'changed': 0, 'applied': not dry}
api2 = server.Api(tmp/'w2.json', support.ops(['default', 'ada'], apply=fake_apply))
def call2(body): return api2.handle('POST', '/api/apply', body)
assert call2({'config': b['config']})[0] == 200 and seen[-1][1:] == (['default', 'ada'], True)
st, j = call2({'config': b['config'], 'profiles': ['ada'], 'dry_run': False}); assert st == 200 and 'job' in j
js = finished(api2, (st, j))
assert js['status'] == 'done' and js['result']['applied'] and seen[-1][1:] == (['ada'], False), js
assert json.loads((tmp/'w2.saved.json').read_text(encoding='utf-8')) == b['config'] and api2.handle('GET', '/api/state')[1]['applied'] == b['config']
assert api2.handle('GET', '/api/job/' + j['job'])[0] == 200 and api2.handle('GET', '/api/job/nope')[0] == 404
assert call2({'config': b['config'], 'dry_run': 0})[0] == 200 and seen[-1][2] is True
assert call2({'config': b['config'], 'profiles': ['Bad Name']})[0] == 400
st, j = call2({'config': b['config'], 'profiles': ['boom'], 'dry_run': False})
js = finished(api2, (st, j))
assert js['status'] == 'failed' and js['error'] == 'hermes CLI not found', js
assert json.loads((tmp/'w2.saved.json').read_text(encoding='utf-8')) == b['config']
assert api.handle('GET', '/api/state')[1]['applied'] is None
assert call2({})[0] == 400
refreshed = []
api4 = server.Api(tmp/'w4.json', support.ops(refresh=refreshed.append, refresh_scores=lambda: refreshed.append('scores')))
for bad in ({}, {'providers': []}, {'providers': ['nope']}, {'providers': 'nous'}): assert api4.handle('POST', '/api/refresh', bad)[0] == 400, bad
r = finished(api4, api4.handle('POST', '/api/refresh', {'providers': ['nous']}))
assert r['status'] == 'done' and refreshed == [['nous']] and r['result']['provider_info']['nous']['ready'] and not r['result']['provider_info']['anthropic']['ready'], r
r = finished(api4, api4.handle('POST', '/api/refresh-scores')); assert refreshed[-1] == 'scores' and 'provider_info' in r['result'], r
removed = []
api3 = server.Api(tmp/'w3.json', support.ops(remove=lambda doc: removed.append(doc) or {'ok': True, 'out': ''}))
st, r = api3.handle('POST', '/api/remove', {'type': 'alias', 'name': 'x', 'all': True}); assert st == 200 and r['ok'] and removed == [{'type': 'alias', 'name': 'x', 'all': True}]
st, r = api3.handle('GET', '/api/snapshot'); assert st == 200 and not r['ok']

# Autopilot: off by default, its settings validated, and a pass that writes once then skips an unchanged selection.
from hermes_roster import autopilot
assert call('GET', '/api/state')[1]['autopilot']['enabled'] is False
assert call('POST', '/api/autopilot', {'minutes': 5})[0] == 400
assert call('POST', '/api/autopilot', {'minutes': 2000})[0] == 400
assert call('POST', '/api/autopilot', {'profiles': ['Bad Name']})[0] == 400
api6 = server.Api(tmp/'w6.json', support.ops(['default', 'ada']))
(tmp/'w6.json').write_text(json.dumps(b['config']), encoding='utf-8')
st, s6 = api6.handle('POST', '/api/autopilot', {'enabled': True, 'minutes': 15, 'profiles': ['default']})
assert st == 200 and s6['autopilot']['enabled'] and s6['autopilot']['minutes'] == 15 and s6['autopilot']['running'] is False, (st, s6)
assert s6['autopilot']['last_run'] is None and s6['autopilot']['next_run'] < time.time(), 'an apply restarts the schedule: the first pass is due at once'
assert api6.handle('POST', '/api/autopilot', {'enabled': True, 'profiles': ['zz-test']})[0] == 400, 'an unknown profile is refused at apply time'
st, s6 = api6.handle('POST', '/api/autopilot', {'enabled': False}); assert st == 200 and not s6['autopilot']['enabled']
st, s6 = api6.handle('POST', '/api/autopilot', {'minutes': 60}); assert st == 200 and s6['autopilot']['minutes'] == 60
pulled, wrote = [], []
sp = api6.autopilot_path
ap = autopilot.read(sp); ap['enabled'] = True; autopilot.write(sp, ap)
def ops(scores=lambda: 'scores refreshed', **over):
    base = {'refresh': lambda names: None, 'select': lambda cfg, names: api6.engine_for(names, []).run_selection({**cfg, 'providers': names}), 'apply': lambda res, profs: wrote.append(profs), 'autopilot_scores': scores}
    return support.ops(**{**base, **over})
ap = autopilot.pass_once(sp, tmp/'w6.json', ops(refresh=pulled.append))
assert pulled and wrote == [['default']] and ap['last_result'].startswith(time.strftime('%Y-%m-%d')), (pulled, wrote, ap['last_result'])
ap2 = autopilot.pass_once(sp, tmp/'w6.json', ops())
assert len(wrote) == 1 and 'unchanged' in ap2['last_result'], (wrote, ap2['last_result'])
staffed = lambda key: lambda cfg, names: {'aliases': [], 'profiles': {}, 'auxiliary': {}, 'staff': {key: {'id': 'm'}}}
for key in ('delegation', 'cron'): autopilot.pass_once(sp, tmp/'w6.json', ops(select=staffed(key), apply=lambda res, profs: wrote.append(key)))
assert wrote[1:] == ['delegation', 'cron'], 'a change of the staff keys alone must be written'
assert autopilot.tick(sp, tmp/'w6.json', ops()) is None, 'a tick before the period must not run'
assert autopilot.read(sp)['next_run'] > time.time()
# settings changed while a pass runs: switching off stops the write, and the pass never restores the old settings
off = autopilot.pass_once(sp, tmp/'w6.json', ops(refresh=lambda names: autopilot.configure(sp, {'enabled': False, 'minutes': 45})))
assert len(wrote) == 3 and 'switched off' in off['last_result'] and (off['enabled'], off['minutes']) == (False, 45), off
# the scores refresh rides on its own interval, not on every pass
calls = []
def scored(): calls.append(1); return 'scores refreshed'
def set_state(**kw): autopilot.write(sp, {**autopilot.read(sp), **kw})
set_state(enabled=True, last_scores=None)
ap3 = autopilot.pass_once(sp, tmp/'w6.json', ops(scored))
assert len(calls) == 1 and 'scores refreshed' in ap3['last_result'], ap3['last_result']
assert ap3['last_scores'], 'the refresh time must be recorded'
ap4 = autopilot.pass_once(sp, tmp/'w6.json', ops(scored))
assert len(calls) == 1 and 'scores refreshed' not in ap4['last_result'], 'a second pass inside the interval must not refresh'
set_state(scores_every=0, last_scores=None); autopilot.pass_once(sp, tmp/'w6.json', ops(scored))
assert len(calls) == 1, 'scores_every 0 disables the refresh'
def boom(): raise RuntimeError('quota: 1 call left')
set_state(scores_every=86400); ap5 = autopilot.pass_once(sp, tmp/'w6.json', ops(boom))
assert 'scores not refreshed: quota' in ap5['last_result'], ap5['last_result']
assert not ap5['last_scores'], 'a failed refresh must not record a time: the next pass retries it'
# one owner at a time: the second thread waits for the first to stop, then takes over
def until(cond, what):
    for _ in range(250):
        if cond(): return
        time.sleep(.02)
    raise AssertionError(what)
set_state(enabled=False); first, second = [], []
stop1 = autopilot.start(sp, tmp/'w6.json', ops(refresh=first.append), every=.05); until(lambda: autopilot.read(sp)['running'], 'the first thread never took the lock')
stop2 = autopilot.start(sp, tmp/'w6.json', ops(refresh=second.append), every=.05)
set_state(enabled=True, last_run=None); until(lambda: first, 'no pass ran'); assert not second
until(lambda: autopilot.read(sp)['last_run'], 'the pass never ended')
stop1(); time.sleep(.3); set_state(last_run=None); until(lambda: second, 'the second thread never took over'); assert len(first) == 1
stop2(); until(lambda: not autopilot.running(sp), 'the lock was not given back')
print('ok autopilot-scores')
# a rebuild or a scores refresh must invalidate the page's model cache
st1, b1 = call('POST', '/api/bundle', BASE)
assert b1['models'] and 'models_key' in b1, list(b1)
st2, b2 = call('POST', '/api/bundle', dict(BASE, have=b1['models_key']))
assert 'models' not in b2, 'unchanged files must keep the cache'
f = store.data_path('nous'); before = f.stat().st_mtime_ns
f.touch(); os.utime(f, ns=(before + 10**9, before + 10**9))
st3, b3 = call('POST', '/api/bundle', dict(BASE, have=b1['models_key']))
assert b3.get('models') and b3['models_key'] != b1['models_key'], 'a rebuilt file must reach the page'
print('ok cache-bundle')
# a long refresh must not freeze the page, and two refreshes must never run at once
slow = server.Api(tmp/'w7.json', support.ops(refresh_scores=lambda: time.sleep(.6)))
first = slow.handle('POST', '/api/refresh-scores')
t0 = time.time(); state = slow.handle('GET', '/api/state')[1]; dt = time.time() - t0
assert dt < .5 and state['refreshing'] is True, f'the page waited {dt:.2f}s for the refresh'
assert slow.handle('POST', '/api/refresh-scores')[0] == 409, 'a second refresh started while the first ran'
assert finished(slow, first)['status'] == 'done' and slow.handle('GET', '/api/state')[1]['refreshing'] is False
print('ok refresh non-blocking')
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
from hermes_roster import app
api8 = server.Api(tmp/'w9.json', support.ops(save_scores_key=app.save_scores_key))
assert api8.handle('GET', '/api/state')[1]['scores_key'] is False
for bad in (None, 'x', 'two words here'): assert api8.handle('POST', '/api/scores-key', {'key': bad})[0] == 400, bad
st, r = api8.handle('POST', '/api/scores-key', {'key': ' abc12345xyz '})
assert (st, r) == (200, {'ok': True, 'scores_key': True}), 'the key must never come back in the response'
assert api8.handle('GET', '/api/state')[1]['scores_key'] is True and 'LLMSTATS_API_KEY' not in os.environ
print('ok scores key')
# the page on a local port: same API, for this machine and this origin only
import http.client, threading
from hermes_roster import web
httpd = web.server(server.Api(tmp/'w10.json', support.ops()))
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()


def http_call(method, path, body=None, **headers):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    c.request(method, path, body, {k.replace('_', '-'): v for k, v in headers.items()})
    r = c.getresponse()
    return r.status, r.read(), r


call = json.dumps({'method': 'GET', 'path': '/api/state'})
st, body, r = http_call('GET', '/')
assert st == 200 and b"roster:call" in body and r.getheader('X-Frame-Options') == 'DENY'
st, body, _ = http_call('POST', '/call', call, Content_Type='application/json', Origin=f'http://127.0.0.1:{port}')
assert st == 200 and json.loads(body)['status'] == 200, body
assert http_call('GET', '/', Host='evil.example')[0] == 403, 'DNS rebinding'
assert http_call('POST', '/call', call, Content_Type='application/json', Origin='http://evil.example')[0] == 403
assert http_call('POST', '/call', call, Content_Type='text/plain')[0] == 415, 'a cross-site form must not reach the API'
assert http_call('POST', '/call', '[]', Content_Type='application/json')[0] == 400
assert http_call('GET', '/x')[0] == 404
try: web.server(None, port); raise SystemExit('a port in use was shared')
except OSError: pass
httpd.shutdown(); httpd.server_close()
httpd = web.server(server.Api(tmp/'w10.json', support.ops()), lan=True)
assert httpd.server_address[0] == '0.0.0.0'
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
assert http_call('GET', '/', Host='my-nas:8765')[0] == 200, 'any name of the machine with --lan'
assert http_call('POST', '/call', call, Content_Type='application/json', Host='my-nas', Origin='https://my-nas')[0] == 200
assert http_call('POST', '/call', call, Content_Type='application/json', Host='my-nas', Origin='http://evil.example')[0] == 403
httpd.shutdown(); httpd.server_close()
print('ok local port')
print('ok api')