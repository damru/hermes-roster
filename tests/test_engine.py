"""Fallback choice of the auxiliary slots: twins (same model, same prices, other provider) first, then a model of the opposite kind from another publisher."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))
from hermes_roster import store
import support
support.use_fixture_data()
from hermes_roster import engine as E
from hermes_roster.engine import DEFAULT_AUX, Engine

eng = Engine(store.merged_data(['nous', 'openrouter']))
res = eng.run_selection({'version': 2})
byid = {m['id']: m for m in eng.M}
checked = flipped = 0
for slot, r in res['auxiliary'].items():
    if not (r and r['fallback_id']): continue
    top, fb = byid[r['id']], byid[r['fallback_id']]
    assert top['prov'] != fb['prov'], slot
    checked += 1
    flipped += top['free'] != fb['free']
    if top['free']: assert not fb['free'], (slot, r['id'], r['fallback_id'])
assert checked and flipped, (checked, flipped)

d = store.merged_data(['nous', 'openrouter'])
inc = res['auxiliary']['vision']; base = next(m for m in d['models'] if m['id'] == inc['id'] and m['src'] == inc['src'])
clone = lambda **k: {**base, **k}
twin, promo, other_kind, same_src = clone(src='twin-a'), clone(src='twin-b', pin=base['pin'] + 0.5, ceff=base['ceff'] + 0.4), clone(src='twin-c', free=not base['free']), clone(id='alt-id')
e2 = Engine({**d, 'models': d['models'] + [twin, promo, same_src]})
e3 = Engine({**d, 'models': d['models'] + [twin, other_kind]})
assert [t['src'] for t in e3.twins(next(m for m in e3.M if m['id'] == base['id'] and m['src'] == base['src'])) if t['src'].startswith('twin')] == ['twin-a']
tw = e2.twins(next(m for m in e2.M if m['id'] == base['id'] and m['src'] == base['src']))
assert [(t['src'], t['free']) for t in tw if t['src'].startswith('twin')] == [('twin-a', base['free'])], tw
assert all(t['src'] != base['src'] for t in tw)
r2 = e2.run_selection({'version': 2})['auxiliary']['vision']
assert r2['name'] == inc['name'] and 'twin-a' in [c['src'] for c in r2['chain']] and r2['chain'][-1]['id'] == r2['fallback_id'] and all(c['src'] != 'twin-b' for c in r2['chain']), r2
opencfg = {'version': 2, 'delta': 3.5, 'profiles': {}, 'aux': {}, 'aliases': {
    'small': {'floor': 25}, 'frontier': {'floor': 58},
    'value': {'floor': 0, 'weights': [0, 0, 0, 0, 0, 0, 0, 1]},
    'maxdom': {'floor': 0, 'weights': [0, 0, 0, 0, 0, 0, 1, 0]},
    'best': {'floor': 0}}}
e4 = Engine(d)
ro = e4.run_selection(opencfg)['profiles']['default']
cheapest = min((m for m in e4.M), key=lambda m: (e4.ceff(m, .75), m['id']))
assert ro['value']['cost'] == round(cheapest['ceff'], 4) and ro['value']['q'] == 0, (ro['value'], cheapest)
assert ro['maxdom']['name'] == max((m for m in e4.M if m['Dm'] is not None), key=lambda m: m['Dm'])['name'], ro['maxdom']
best = e4.compute_open('best', e4.def_w('p', 'default'))
assert ro['best']['name'] == best['m']['name'] and ro['best']['cost'] == round(best['co'], 4), (ro['best'], best['m']['name'])
ind = [0.8, 0.8, 0, 0, 0, 0, 0, 0.3]
custom, *_ = e4.config_to_custom({'version': 2, 'profiles': {'default': {'weights': ind}}})
assert custom['p:default'] == ind, custom
for bad in ([0, 0, 0, 0, 0, 0, 0, 0.3], [1.5, 0, 0, 0, 0, 0, 0, 0.3], [0.5, 0, 0, 0, 0, 0, 0, 0.96]):
    try: e4.config_to_custom({'version': 2, 'profiles': {'default': {'weights': bad}}}); raise AssertionError(bad)
    except ValueError: pass
assert list(E.PRESETS) == ['default', 'assistant', 'coding', 'intern', 'researcher', 'writer']
for name, p in E.PRESETS.items():
    w = p['weights']
    assert len(w) == 8 and all(0 <= x <= 1 for x in w) and sum(w[:E.NQ]) > 0 and w[E.ECO] <= 0.95 and p['desc'], (name, p)
assert e4.def_w('p', 'default') == E.PRESETS['default']['weights']
e4.add_profiles(['uncalibrated'])
assert e4.def_w('p', 'uncalibrated') == e4.def_w('p', 'default'), 'an uncalibrated profile takes the weights of the default one'
for pid, spec in E.PROFILE_SPECS.items():
    if pid == 'default': continue
    dw = e4.def_w('p', pid)
    assert abs(max(dw[:E.NQ]) - 1) < 1e-9 and abs(dw[E.ECO] - (1 - spec[3])) < 1e-9, (pid, dw)
dw_old = [0.6/0.9*0.7, 0.1/0.9*0.7, 0, 0.2/0.9*0.7, 0, 0, 0]
assert all(abs(E.Engine.qtask(m, dw_old) - E.Engine.qtask(m, e4.def_w('p', 'ada')[:E.NQ])) < 1e-9 for m in e4.M if any(m.get(f) is not None for f in E.QF))
bndcfg = dict(opencfg, aliases={**opencfg['aliases'], 'budget': {'floor': 0, 'max_cost': 2}, 'capped': {'floor': 0, 'sat': 54}})
rb = Engine(d).run_selection(bndcfg)['profiles']['default']
assert rb['budget']['cost'] <= 2, rb['budget']
assert rb['capped']['q'] <= 54, rb['capped']
assert ro['small']['name'] and ro['frontier']['name'], 'a band disappeared when an open alias was added'

# free_only: a provider marked free-only keeps its free models alone, its paid ones never incumbents
d2 = store.merged_data(['nous', 'openrouter'])
efo = Engine(d2, ['openrouter'])
assert all(m['free'] or m['src'] != 'openrouter' for m in efo.M), 'a paid openrouter model survived free_only'
assert any(m['src'] == 'openrouter' and m['free'] for m in efo.M), 'the free openrouter models disappeared'
rfo = efo.run_selection(opencfg)
paid = {(m['id'], m['src']) for m in d2['models'] if m['src'] == 'openrouter' and not m['free']}
def picked(r):
    out = set()
    for x in r['profiles'].values():
        for e in (x or {}).values():
            if e: out.add((e['id'], e['src']))
    for e in (r['auxiliary'] or {}).values():
        if e:
            out.add((e['id'], e['src'])); out.update((c['id'], c['src']) for c in (e.get('chain') or []))
    return out
assert not (picked(rfo) & paid), 'a paid openrouter model was picked under free_only'
assert picked(rfo), 'nothing was picked under free_only'
assert Engine(d2, []).M == Engine(d2).M, 'an empty free_only must not filter anything'

# staff: mother keys, 1 to 5 segments, elected like an auxiliary slot, no key extending another
scfg = {**opencfg, 'staff': {'delegation': {}, 'model': {}, 'team.review': {'weights': [.4, .4, 0, 0, 0, 0, 0, .2], 'sat': 48}}}
out = e4.run_selection(scfg)
assert sorted(out['staff']) == ['delegation', 'model', 'team.review'], out['staff']
assert all(out['staff'][k] and out['staff'][k]['id'] and out['staff'][k]['src'] for k in out['staff']), out['staff']
c = e4.custom_to_config(e4.config_to_custom(scfg)[0], 3.5, [], [], ([], True), ['delegation', 'team.review'])
assert c["staff"]["delegation"] == {"weights": [E.rd4(x) for x in e4.def_w("e", "delegation")[:8]], "sat": 40}, c["staff"]
assert c['staff']['team.review'] == {'weights': [.4, .4, 0, 0, 0, 0, 0, .2], 'sat': 48}, c['staff']
assert 'staff' not in e4.custom_to_config({}, 3.5, [], [], ([], True), []), 'an empty staff section must not be written'
for bad in ('', 'a..b', '.a', 'a.', 'a b', 'A.b', 'a.b.c.d.e.f', 3, {'a.b': 1}):
    try: E.check_staff_key(bad); raise AssertionError(bad)
    except ValueError: pass
for bad in ({'a.b': {}, 'a': {}}, {'a': {}, 'a.b.c': {}}, 'nope', [1], {'a': 3}, {'a': {'weights': [1, 2]}}, {'a': {'sat': 99}}):
    try: e4.run_selection({**opencfg, 'staff': bad}); raise AssertionError(bad)
    except ValueError: pass
assert E.check_staff(None) == {} and E.STAFF_MAX == 5
assert e4.def_w('e', 'x') == e4.def_w('e', 'y') and len(e4.def_w('e', 'x')) == 9 and e4.def_w('e', 'x')[8] == 40
print('ok staff')
