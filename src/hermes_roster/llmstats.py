"""LLM Stats API (https://api.llm-stats.com/stats/v1, Bearer key) -> the scores file `<data>/llmstats.json`.
The value used is `conservative_rating`, the score the site shows (e.g. 59.9); the `score` of a ranking row and `top_scores` are raw values, not comparable.
Coverage: the top `TOP` of every category ranking (one call per category) first, then `/models/{id}/history?kind=ranking` (every category in one call) for the models a provider serves that no ranking covers, the ones read longest ago first, inside the calls the plan has left.
The file keeps every category the API gives; `catalog.json_scores` picks the columns when it reads."""
import json, time
import urllib.error, urllib.parse

from .catalog import COLS, norm, parse_scores, pick_categories
from .providers import http_json

BASE = 'https://api.llm-stats.com/stats/v1'
SCHEMA = 1
TOP = 50
FIXED_CALLS = 5
PER_MINUTE = 45
LEGACY = dict(score='general', reas='reasoning', code='code', agents='agents', math='math', search='search', writing='writing', vision='vision', tools='tool_calling', longctx='long_context', finance='finance', legal='legal', health='healthcare')
_last = [0.0]


def get(path, key, **query):
    """GETs one API route, at most `PER_MINUTE` calls a minute (the plan allows a burst of 50); an HTTP error becomes a RuntimeError naming the route and the status (the key is never in the message)."""
    time.sleep(max(0.0, _last[0] + 60 / PER_MINUTE - time.monotonic())); _last[0] = time.monotonic()
    try: return http_json(f"{BASE}{path}" + ('?' + urllib.parse.urlencode(query) if query else ''), key)
    except urllib.error.HTTPError as e: raise RuntimeError(f'LLM Stats {path}: HTTP {e.code}' + (' (invalid or missing key)' if e.code in (401, 403) else ' (rate limit or daily quota)' if e.code == 429 else '')) from e


def load(text):
    """{normalized name: {id, name, ratings, evaluated}} of a scores file text: the JSON file, or the older `name|score|...` text (ids unknown, ratings under the category ids of `LEGACY`); empty text gives an empty dict."""
    if not text.strip(): return {}
    if text.lstrip().startswith('{'): return {norm(m['name']): m for m in json.loads(text)['models']}
    return {k: {'id': None, 'name': r['name'], 'ratings': {LEGACY[c]: r[c] for c in COLS if r[c] is not None}, 'evaluated': {}} for k, r in parse_scores(text).items()}


def model_ids(key):
    """{normalized name: (model id, name)} of every model of the API (pages of 200)."""
    out, cursor = {}, None
    while True:
        page = get('/models', key, limit=200, **({'cursor': cursor} if cursor else {}))
        out.update({norm(m['name']): (m['id'], m['name']) for m in page['models']})
        cursor = page.get('next_cursor')
        if not cursor: return out


def latest_ratings(key, model_id):
    """{category id: (conservative_rating, benchmarks_evaluated)} of a model, the latest capture of the last 7 days."""
    since = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 7 * 86400))
    best = {}
    for p in get(f'/models/{model_id}/history', key, kind='ranking', **{'from': since})['points']:
        r = p['payload'].get('conservative_rating')
        if r is not None and p['date'] >= best.get(p['category_id'], ('',))[0]: best[p['category_id']] = (p['date'], r, p['payload'].get('benchmarks_evaluated'))
    return {c: (r, n) for c, (d, r, n) in best.items()}


def top_models(key):
    """{normalized name: {id, name, ratings, evaluated}} of the top `TOP` of the general ranking: one call, the models every profile competes with."""
    out = {}
    for m in get('/rankings', key, category='general', limit=TOP)['models']:
        if m.get('conservative_rating') is None: continue
        rec = {'id': m['model_id'], 'name': m['model_name'], 'ratings': {'general': m['conservative_rating']}, 'evaluated': {}}
        if m.get('benchmarks_evaluated') is not None: rec['evaluated']['general'] = m['benchmarks_evaluated']
        out[norm(m['model_name'])] = rec
    return out


def _stale(seen, today, max_age):
    """True when a model read on `seen` (YYYY-MM-DD) is due again: never read, unreadable date, or at least `max_age` days old."""
    if not seen: return True
    try: return (time.mktime(time.strptime(today, '%Y-%m-%d')) - time.mktime(time.strptime(seen, '%Y-%m-%d'))) / 86400 >= max_age
    except (ValueError, OverflowError): return True


def fetch_models(key, names, budget=None, old=None, max_age=0, unrated=None):
    """The top of the general ranking plus every model the API knows, read from their history:
    ({normalized name: {id, name, ratings, evaluated, seen}}, names the API does not know, ids whose history call failed, the names left for a later run).
    `names` is only used to report the ones the API does not know: the API's own model list is the source, so the file ends up holding every rated model. A model read less than `max_age` days ago is skipped, `old` gives the `seen` of the models in the file and `unrated` that of the ones read and found without a general rating, `budget` caps the history calls and they go to the models never read, then the ones read longest ago."""
    out = top_models(key)
    known = model_ids(key)
    today = time.strftime('%Y-%m-%d')
    seen = lambda k: ((old or {}).get(k) or {}).get('seen') or (unrated or {}).get(k)
    todo = [(k, mid, name) for k, (mid, name) in known.items() if _stale(seen(k), today, max_age)]
    todo.sort(key=lambda t: (1 if t[0] in (old or {}) or t[0] in (unrated or {}) else 0, seen(t[0]) or ''))
    keep, later = (todo, []) if budget is None else (todo[:max(budget, 0)], todo[max(budget, 0):])
    failed = []
    for k, mid, name in keep:
        try: r = latest_ratings(key, mid)
        except RuntimeError as e:
            if '429' in str(e) or '401' in str(e): raise
            failed.append(mid); continue
        out[k] = {'id': mid, 'name': name, 'ratings': {c: v[0] for c, v in r.items()},
                  'evaluated': {c: v[1] for c, v in r.items() if v[1] is not None}, 'seen': today}
    missing = [n for n in names if norm(n) not in known and norm(n) not in out]
    return out, missing, failed, [t[2] for t in later]


def merge(old, new):
    """Models of the new file: the API ratings win category by category, a category the API did not give keeps its old value, a model only in the old file is kept as it was, `seen` included. A model without a general rating is left out: it cannot be an incumbent. Sorted by general rating, then name, so a diff only shows real changes."""
    out = {}
    for k in list(new) + [k for k in old if k not in new]:
        o, n = old.get(k, {}), new.get(k, {})
        m = {'id': n.get('id') or o.get('id'), 'name': n.get('name') or o['name'], 'ratings': {**o.get('ratings', {}), **n.get('ratings', {})}, 'evaluated': {**o.get('evaluated', {}), **n.get('evaluated', {})}}
        if n.get('seen') or o.get('seen'): m['seen'] = n.get('seen') or o['seen']
        m['ratings'], m['evaluated'] = dict(sorted(m['ratings'].items())), dict(sorted(m['evaluated'].items()))
        if 'general' in m['ratings']: out[k] = m
    return sorted(out.values(), key=lambda m: (-m['ratings']['general'], m['name']))


def load_unrated(text):
    """{normalized name: date} of the models already read and found without a general rating, so they are not read again before `max_age` days."""
    if not text.strip().startswith('{'): return {}
    return {norm(n): d for n, d in (json.loads(text).get('unrated') or {}).items()}


def refresh_scores(key, old_text, today=None, extra_names=(), max_age=0):
    """New scores file text from the API and the log of what was fetched. The file mirrors the API's model list: every model it knows is read, without waiting for a provider catalog to mention it, and the ones without a general rating are kept in `unrated` with their read date. `extra_names` are models a provider serves that the API does not list; they cost nothing, only reported. A model read less than `max_age` days ago is left alone, so the daily cost stays under the plan's quota. The text is the old one, date included, when nothing changed. Raises RuntimeError without a key, when the daily quota cannot cover the calls, or on an API error."""
    if not key: raise RuntimeError('LLMSTATS_API_KEY is not set (put it in roster\'s .env file, see `roster --help`)')
    old, unr = load(old_text), load_unrated(old_text)
    names = sorted({m['name'] for m in old.values()} | {n for n in extra_names if n})
    left = get('/account', key)['usage'].get('remaining')
    fixed = FIXED_CALLS
    budget = None if left is None else left - fixed
    if budget is not None and budget < 0: raise RuntimeError(f'LLM Stats quota: {left} calls left today, {fixed} needed for the ranking and the model list')
    new, missing, failed, later = fetch_models(key, names, budget=budget, old=old, max_age=max_age, unrated=unr)
    models = merge(old, new)
    rated = {norm(m['name']) for m in models}
    unrated = {k: d for k, d in unr.items() if k not in rated}
    unrated.update({k: v['seen'] for k, v in new.items() if v.get('seen') and 'general' not in (v.get('ratings') or {})})
    label = {k: m['name'] for k, m in old.items()}; label.update({k: v['name'] for k, v in new.items()})
    doc = {'schema': SCHEMA, 'fetched_at': today or time.strftime('%Y-%m-%d'), 'source': 'LLM Stats API (conservative_rating)',
           'models': models, 'unrated': {label.get(k, k): d for k, d in sorted(unrated.items())}}
    same = old_text.lstrip().startswith('{') and {k: v for k, v in json.loads(old_text).items() if k != 'fetched_at'} == {k: v for k, v in doc.items() if k != 'fetched_at'}
    text = old_text if same else json.dumps(doc, ensure_ascii=False, indent=1) + '\n'
    log = f"LLM Stats: {len(new)} models read from the API, {len(models)} rated in the file, {len(unrated)} read without a rating" + ('' if not same else ', no change')
    if missing: log += f"; {len(missing)} served by a provider but unknown to the API, old values kept ({', '.join(missing[:5])}{'…' if len(missing) > 5 else ''})"
    if failed: log += f"; {len(failed)} calls failed, old values kept"
    if later: log += f"; {len(later)} models left for a later run (plan quota)"
    return text, log
