"""LLM Stats API (https://api.llm-stats.com/stats/v1, Bearer key) -> the scores file `llmstats.txt`.
The value used is `conservative_rating`, the score the site shows (e.g. 59.9); the `score` of a ranking row and `top_scores` are raw values, not comparable.
It is read per model from `/models/{id}/history?kind=ranking` (every category in one call), so models outside the top 50 of a ranking are covered too."""
import time
import urllib.error, urllib.parse

from catalog import COLS, norm, parse_scores
from providers import http_json

BASE = 'https://api.llm-stats.com/stats/v1'
HEADER = 'name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health'
WANT = dict(score=('general', 'overall'), reas=('reasoning',), code=('coding', 'code'), agents=('agent',), math=('math',), search=('search',), writing=('writing',), vision=('vision',), tools=('tool',), longctx=('longcontext',), finance=('finance',), legal=('legal',), health=('health',))
TOP = 50
FIXED_CALLS = 4
PER_MINUTE = 45
_last = [0.0]


def get(path, key, **query):
    """GETs one API route, at most `PER_MINUTE` calls a minute (the plan allows a burst of 50); an HTTP error becomes a RuntimeError naming the route and the status (the key is never in the message)."""
    time.sleep(max(0.0, _last[0] + 60 / PER_MINUTE - time.monotonic())); _last[0] = time.monotonic()
    try: return http_json(f"{BASE}{path}" + ('?' + urllib.parse.urlencode(query) if query else ''), key)
    except urllib.error.HTTPError as e: raise RuntimeError(f'LLM Stats {path}: HTTP {e.code}' + (' (invalid or missing key)' if e.code in (401, 403) else ' (rate limit or daily quota)' if e.code == 429 else '')) from e


def pick_categories(ids):
    """Column -> category id among `ids`: the first id whose normalized name matches the column's wanted names (exactly for `score`, by substring for the others); columns without one are left out."""
    out = {}
    for col, names in WANT.items():
        for i in ids:
            n = norm(i)
            if any(n == w if col == 'score' else w in n for w in names): out[col] = i; break
    return out


def model_ids(key):
    """{normalized name: model id} of every model of the API (pages of 200)."""
    out, cursor = {}, None
    while True:
        page = get('/models', key, limit=200, **({'cursor': cursor} if cursor else {}))
        out.update({norm(m['name']): m['id'] for m in page['models']})
        cursor = page.get('next_cursor')
        if not cursor: return out


def latest_ratings(key, model_id):
    """{category id: conservative_rating} of a model, the latest capture of the last 7 days."""
    since = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 7 * 86400))
    best = {}
    for p in get(f'/models/{model_id}/history', key, kind='ranking', **{'from': since})['points']:
        r = p['payload'].get('conservative_rating')
        if r is not None and p['date'] >= best.get(p['category_id'], ('',))[0]: best[p['category_id']] = (p['date'], r)
    return {c: r for c, (d, r) in best.items()}


def fetch_rows(key, names):
    """Ratings of the models called `names` plus the top `TOP` of the general ranking, as ({normalized name: {name, column: value}}, names the API does not know, models whose call failed)."""
    top = get('/rankings', key, category='general', limit=TOP)['models']
    ids = {norm(m['model_name']): m['model_id'] for m in top}
    known = model_ids(key)
    missing = [n for n in names if norm(n) not in known and norm(n) not in ids]
    ids.update({norm(n): known[norm(n)] for n in names if norm(n) in known})
    ratings, failed = {}, []
    for k, mid in ids.items():
        try: ratings[k] = latest_ratings(key, mid)
        except RuntimeError as e:
            if '429' in str(e) or '401' in str(e): raise
            failed.append(mid)
    cats = pick_categories(sorted({c for r in ratings.values() for c in r}))
    label = {norm(m['model_name']): m['model_name'] for m in top} | {norm(n): n for n in names}
    rows = {k: {'name': label.get(k) or k, **{col: r[cat] for col, cat in cats.items() if cat in r}} for k, r in ratings.items()}
    return rows, missing, failed


def merge(old_text, rows):
    """The scores file text: the API values win, a column the API did not give keeps the old value of the same model, a model only in the old file is kept as it was. A model without an overall score is left out: it cannot be an incumbent."""
    old = parse_scores(old_text) if old_text else {}
    names = dict.fromkeys(list(rows) + list(old))
    fmt = lambda v: '' if v is None else f'{v:g}'
    lines = [HEADER]
    for k in names:
        new, prev = rows.get(k, {}), old.get(k, {})
        vals = [new[c] if c in new else prev.get(c) for c in COLS]
        if vals[0] is not None: lines.append('|'.join([new.get('name') or prev['name']] + [fmt(v) for v in vals]))
    return '\n'.join(lines) + '\n'


def refresh_scores(key, old_text):
    """New scores file text from the API and the log of what was fetched; raises RuntimeError without a key, when the daily quota cannot cover the calls, or on an API error."""
    if not key: raise RuntimeError('LLMSTATS_API_KEY is not set (put it in the .env file at the repository root)')
    names = [r['name'] for r in parse_scores(old_text).values()] if old_text else []
    left = get('/account', key)['usage'].get('remaining')
    need = len(names) + FIXED_CALLS
    if left is not None and left < need: raise RuntimeError(f'LLM Stats quota: {left} calls left today, about {need} needed')
    rows, missing, failed = fetch_rows(key, names)
    text = merge(old_text, rows)
    log = f"LLM Stats: {len(rows)} models read from the API, {len(text.splitlines()) - 1} in the file"
    if missing: log += f"; {len(missing)} not found in the API, old values kept ({', '.join(missing[:5])}{'…' if len(missing) > 5 else ''})"
    if failed: log += f"; {len(failed)} calls failed, old values kept"
    return text, log
