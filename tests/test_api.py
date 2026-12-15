"""Teste l'API de `roster serve` sans socket : routes, validation et enregistrement des poids."""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))
import roster, server

tmp = Path(tempfile.mkdtemp())
page = tmp/'page.html'; page.write_text('<html>ok</html>', encoding='utf-8')
api = server.Api(roster.merged_data, lambda: {'detected': False, 'profiles': [{'name': 'default', 'description': ''}], 'aux': []}, roster.pick_providers, tmp/'w.json', page)


def call(method, path, body=None):
    st, ct, data = api.handle(method, path, json.dumps(body).encode() if body is not None else b'')
    return st, (json.loads(data) if ct == 'application/json' else data.decode())


ALIASES = {'list': [{'id': 'small', 'floor': 25}, {'id': 'big', 'floor': 50}], 'free': False}
BASE = {'providers': ['nous'], 'delta': 3.5, 'aliases': ALIASES, 'custom': {}, 'aux': ['vision'], 'edit': {'k': 'p', 'id': 'default'}, 'pr': 'default'}
assert call('GET', '/') == (200, '<html>ok</html>')
assert call('GET', '/nope')[0] == 404
st, s = call('GET', '/api/state'); assert st == 200 and s['saved'] is None and s['providers'] == ['nous', 'openrouter']
st, b = call('POST', '/api/bundle', BASE)
assert st == 200 and b['order'] == ['small', 'big'] and set(b['profiles']['ada']) == {'small', 'big'} and list(b['aux']) == ['vision'], b.get('error')
assert len(b['qpr']) == len(b['models']) and 'free' not in b['config']['aliases'] and b['edit']['lam_default'] > 0
st, b2 = call('POST', '/api/bundle', {**BASE, 'have': b['models_key']}); assert st == 200 and 'models' not in b2
st, b3 = call('POST', '/api/bundle', {**BASE, 'custom': {'p:ada': [.1, .1, 0, .1, 0, 0, 0, .7]}}); assert st == 200 and b3['config']['profiles']['ada']['weights'][-1] == .7
assert call('POST', '/api/bundle', {**BASE, 'providers': ['zz']})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'custom': {'p:ada': [1, 2]}})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'edit': {'k': 'a', 'id': 'absent'}})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'hermes_profiles': [{'name': 'Bad Name'}]})[0] == 400
assert call('POST', '/api/bundle', {**BASE, 'aliases': {'list': [{'id': 'a', 'floor': 20}, {'id': 'b', 'floor': 20}], 'free': True}})[0] == 400
assert api.handle('POST', '/api/bundle', b'[1]')[0] == 400
st, r = call('POST', '/api/config', {'config': {'version': 1, 'profiles': {'ada': {'weights': [.5, .2, .1, .2]}}}}); assert st == 200 and r['custom']['p:ada'][3] == .1 and r['aliases']['free']
assert call('POST', '/api/config', {'config': {'version': 9}})[0] == 400
assert call('POST', '/api/save', {'config': b['config']})[0] == 200 and json.loads((tmp/'w.json').read_text(encoding='utf-8')) == b['config']
assert call('GET', '/api/state')[1]['saved'] == b['config']
assert call('POST', '/api/save', {'config': {'version': 2, 'delta': 99}})[0] == 400
print('ok api')
