"""Model catalog: a provider adapter (see providers.py) + LLM-Stats scores -> data-<provider>.json."""
import json, math, re, statistics as st
from collections import defaultdict

from engine import Engine
from providers import PROVIDERS

ALIASES = {'amazonergo': 'ergo10'}
norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())


def fetch(provider, key=None, timeout=60):
    """GETs the raw catalog of `provider` (a name of PROVIDERS)."""
    return PROVIDERS[provider].fetch(key, timeout)


COLS = ['score', 'reas', 'code', 'agents', 'math', 'search', 'writing', 'vision', 'tools', 'longctx', 'finance', 'legal', 'health']
GROUPS = dict(S=('reas', 'math'), C=('code',), Ag=('agents', 'tools', 'search'), V=('vision',), Lc=('longctx',), Dm=('writing', 'finance', 'legal', 'health'))


WANT = dict(score=('general', 'overall'), reas=('reasoning',), code=('coding', 'code'), agents=('agent',), math=('math',), search=('search',), writing=('writing',), vision=('vision',), tools=('tool',), longctx=('longcontext',), finance=('finance',), legal=('legal',), health=('health',))


def pick_categories(ids):
    """Column of COLS -> category id among `ids`: the first id whose normalized name matches the column's wanted names (exactly for `score`, by substring for the others); columns without one are left out."""
    out = {}
    for col, names in WANT.items():
        for i in ids:
            n = norm(i)
            if any(n == w if col == 'score' else w in n for w in names): out[col] = i; break
    return out


def json_scores(doc):
    """`data/llmstats.json` (`models`: id, name, `ratings` by category) -> the rows of `parse_scores`; the columns are chosen here, from the categories the file holds."""
    cats = pick_categories(sorted({c for m in doc['models'] for c in m['ratings']}))
    return {norm(m['name']): dict(name=m['name'], **{col: m['ratings'].get(cats.get(col)) for col in COLS}) for m in doc['models']}


def parse_scores(text):
    """The older scores text file: name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health -> {normalized name: {name, one float or None per COLS}}."""
    rows = {}
    for l in text.splitlines()[1:]:
        c = l.split('|')
        if len(c) < 2 or not c[0]: continue
        rows[norm(c[0])] = dict(name=c[0], **{k: (float(c[i+1]) if i+1 < len(c) and c[i+1] != '' else None) for i, k in enumerate(COLS)})
    return rows


def read_scores(text):
    """The scores of the file (the JSON of `json_scores`, or the older `name|score|...` text of `parse_scores`), each index aligned to the overall score scale, then grouped into axes (GROUPS) by averaging the available indices."""
    rows = json_scores(json.loads(text)) if text.lstrip().startswith('{') else parse_scores(text)

    def align(key):
        pairs = [(r[key], r['score']) for r in rows.values() if r[key] is not None and r['score'] is not None]
        xs, ys = zip(*pairs); mx, my, sx, sy = st.mean(xs), st.mean(ys), st.pstdev(xs), st.pstdev(ys)
        return lambda v: None if v is None else my + (v-mx)*sy/sx
    AL = {k: align(k) for k in COLS[1:]}
    for r in rows.values():
        for g, keys in GROUPS.items():
            v = [x for x in (AL[k](r[k]) for k in keys) if x is not None]
            r[g] = sum(v)/len(v) if v else None
        if r['S'] is None: r['S'] = r['score']
        r['P'] = r['score']
    return rows


def tier_of(q): return 'frontier' if q >= 58 else 'deep' if q >= 50 else 'medium' if q >= 40 else 'small'


def build(provider, catalog, scores_text, list_prices=None):
    """Kept models (prices, capabilities, quality axes, alias), in the data-<provider>.json format."""
    rows = read_scores(scores_text)
    adapter = PROVIDERS[provider]
    LIST = list_prices if list_prices is not None else adapter.list_prices
    entries = adapter.entries(catalog); log = defaultdict(list); cands = {}; unrated = []
    for e in entries:
        mid = e['id']
        if e['skip']: log[e['skip']].append(mid); continue
        k = ALIASES.get(norm(e['name']), norm(e['name']))
        if k not in rows or rows[k]['score'] is None:
            log['no score'].append(mid)
            unrated.append(dict(id=mid, name=e['name'], prov=e.get('prov') or mid.split('/')[0], pin=round(e['pin'], 6), pout=round(e['pout'], 6),
                                free=e['free'], tools=e['tools'], vision=e['vision'], ctx=e['ctx']))
            continue
        base = mid.replace(':free', '')
        rec = dict(id=mid, key=k, name=rows[k]['name'], pin=e['pin'], pout=e['pout'], free=e['free'], tools=e['tools'], vision=e['vision'],
                   ctx=e['ctx'], prov=e.get('prov') or mid.split('/')[0], promo=(base in LIST and not e['free']), r=rows[k])
        ck = (k, e['free'])
        if ck in cands:
            log['duplicate (same model)'].append(f"{mid} vs {cands[ck]['id']}")
            if e['pin']+e['pout'] >= cands[ck]['pin']+cands[ck]['pout']: continue
        cands[ck] = rec
    for c in cands.values():
        c['tier'] = tier_of(c['r']['score'])
    n = lambda v: None if v is None else round(v, 6)
    models = [dict(id=c['id'], name=c['name'], prov=c['prov'], tier=c['tier'], score=c['r']['score'], Sx=n(c['r']['S']), P=n(c['r']['P']),
                   Cd=n(c['r']['C']), Ag=n(c['r']['Ag']), V=n(c['r']['V']), Lc=n(c['r']['Lc']), Dm=n(c['r']['Dm']), pin=round(c['pin'], 6), pout=round(c['pout'], 6),
                   ceff=round(Engine.ceff(c, .75), 4), free=c['free'], promo=c['promo'], tools=c['tools'], vision=c['vision'], ctx=c['ctx']) for c in cands.values()]
    return dict(models=models, n_nous=len(entries), n_scored=len(models), log={k: len(v) for k, v in log.items()}, unrated=unrated, provider=provider)


def merge(parts):
    """[(provider, data)] -> a single data set: each model carries `src`."""
    models, log, n = [], defaultdict(int), 0
    for k, d in parts:
        models += [{**m, 'src': k} for m in d['models']]
        n += d['n_nous']
        for l, v in d['log'].items(): log[l] += v
    unscored = [{**u, 'src': k} for k, d in parts for u in (d.get('unrated') or [])]
    return {**parts[0][1], 'models': models, 'unrated': unscored, 'log': dict(log), 'n_nous': n, 'n_scored': len(models), 'fetched_at': max((d.get('fetched_at') or '' for _, d in parts), default='') or None}
