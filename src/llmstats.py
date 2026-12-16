"""LLM Stats API (https://api.llm-stats.com/stats/v1, Bearer key): category rankings -> the scores file `llmstats.txt`. The value of a ranking row is its `conservative_rating` (the score the site shows, e.g. 59.9); its `score` is the raw TrueSkill value, not comparable."""
import urllib.error, urllib.parse

from catalog import COLS, norm, parse_scores
from providers import http_json

BASE = 'https://api.llm-stats.com/stats/v1'
HEADER = 'name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health'
WANT = dict(score=('general', 'overall'), reas=('reasoning',), code=('coding', 'code'), agents=('agent',), math=('math',), search=('search',), writing=('writing',), vision=('vision',), tools=('tool',), longctx=('longcontext',), finance=('finance',), legal=('legal',), health=('health',))
TOP = 50


def get(path, key, **query):
    """GETs one API route; an HTTP error becomes a RuntimeError naming the route and the status (the key is never in the message)."""
    try: return http_json(f"{BASE}{path}" + ('?' + urllib.parse.urlencode(query) if query else ''), key)
    except urllib.error.HTTPError as e: raise RuntimeError(f'LLM Stats {path}: HTTP {e.code}' + (' (invalid or missing key)' if e.code in (401, 403) else '')) from e


def pick_categories(ids):
    """Column -> category id among `ids`: the first id whose normalized name matches the column's wanted names (exactly for `score`, by substring for the others); columns without one are left out."""
    out = {}
    for col, names in WANT.items():
        for i in ids:
            n = norm(i)
            if any(n == w if col == 'score' else w in n for w in names): out[col] = i; break
    return out


def fetch_columns(key):
    """{normalized name: {name, column: value}} from the top `TOP` of each category the API offers, and the columns that found no category."""
    bench = get('/benchmarks', key)['benchmarks']
    ids = sorted({c for b in bench for c in b.get('categories', [])} | {'general'})
    cats = pick_categories(ids)
    rows = {}
    for col, cat in cats.items():
        for m in get('/rankings', key, category=cat, limit=TOP)['models']:
            if m.get('conservative_rating') is not None: rows.setdefault(norm(m['model_name']), {'name': m['model_name']})[col] = m['conservative_rating']
    return rows, [c for c in COLS if c not in cats]


def merge(old_text, rows):
    """The scores file text: the API values win, a column the API did not give keeps the old value of the same model, a model only in the old file is kept as it was. A model without an overall score (not in the top of the general ranking) is left out: it cannot be an incumbent."""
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
    """New scores file text from the API and the log of what was fetched; raises RuntimeError without a key or on an API error."""
    if not key: raise RuntimeError('LLMSTATS_API_KEY is not set (put it in the .env file at the repository root)')
    rows, missing = fetch_columns(key)
    text = merge(old_text, rows)
    return text, f"LLM Stats: {len(rows)} models from the API, {len(text.splitlines()) - 1} in the file" + (f"; no category for {', '.join(missing)}: old values kept" if missing else '')
