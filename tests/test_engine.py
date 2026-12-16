"""Fallback choice of the auxiliary slots: a free incumbent gets a paid fallback and a paid one a free fallback when one exists."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'src'))
import store, support
support.use_fixture_data()
from engine import DEFAULT_AUX, Engine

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
print('ok engine')
