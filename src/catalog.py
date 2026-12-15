"""Model catalog: a provider API (Nous, OpenRouter) + LLM-Stats scores -> data-<provider>.json."""
import json, math, re, statistics as st, urllib.request
from collections import defaultdict

PROVIDERS = {
    'nous': dict(url='https://inference-api.nousresearch.com/v1/models', key_env='NOUS_API_KEY', hermes='nous'),
    'openrouter': dict(url='https://openrouter.ai/api/v1/models?limit=500', key_env='OPENROUTER_API_KEY', hermes='openrouter'),
}
CREF_LO, CREF_HI, PHI = 0.10, 60.0, 0.5
TIERS = ['small', 'medium', 'deep', 'frontier']
NOUS_LIST = {'upstage/solar-mini-4-5': (0.10, 0.40), 'tencent/hy4': (0.83, 2.50), 'upstage/solar-pro-4-contributor': (0.30, 1.20),
             'google/gemini-3.7-flash': (1.50, 7.50), 'upstage/solar-pro4': (0.30, 1.20)}
ALIASES = {'amazonergo': 'ergo10'}
norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())


def fetch(provider, key=None, timeout=60):
    """GET the catalog. The key (Authorization: Bearer) is optional: the header is only sent when one is provided."""
    p = PROVIDERS[provider]
    req = urllib.request.Request(p['url'], headers={'Accept': 'application/json', **({'Authorization': f'Bearer {key}'} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.load(r)


COLS = ['score', 'reas', 'code', 'agents', 'math', 'search', 'writing', 'vision', 'tools', 'longctx', 'finance', 'legal', 'health']
GROUPS = dict(S=('reas', 'math'), C=('code',), Ag=('agents', 'tools', 'search'), V=('vision',), Lc=('longctx',), Dm=('writing', 'finance', 'legal', 'health'))


def read_scores(text):
    """llmstats.txt : name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health.
    Each index is aligned to the overall score scale, then grouped into axes (GROUPS) by averaging the available indices."""
    rows = {}
    for l in text.splitlines()[1:]:
        c = l.split('|')
        if len(c) < 2 or not c[0]: continue
        rows[norm(c[0])] = dict(name=c[0], **{k: (float(c[i+1]) if i+1 < len(c) and c[i+1] != '' else None) for i, k in enumerate(COLS)})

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


def build(provider, catalog, scores_text, prof, auxspec, list_prices=None):
    """Kept models (prices, capabilities, quality axes, alias) + p75 per alias, in the data.json format."""
    rows = read_scores(scores_text)
    LIST = list_prices if list_prices is not None else (NOUS_LIST if provider == 'nous' else {})
    data = catalog['data']; log = defaultdict(list); cands = {}
    for m in data:
        mid = m['id']
        if 'embeddings' in m['architecture']['modality']: log['embeddings excluded'].append(mid); continue
        if mid.endswith(':batch') or mid.startswith('~'): log['aliases/batch merged'].append(mid); continue
        if re.search(r'\((US|EU|TEE)\)', m['name']) or re.search(r':(US|EU|tee)$', mid) or (':' in mid and not mid.endswith(':free')):
            log['region/TEE variant merged'].append(mid); continue
        name = re.sub(r'\s*\((free)\)', '', m['name'].split(': ', 1)[-1], flags=re.I)
        k = ALIASES.get(norm(name), norm(name))
        if k not in rows: log['no score'].append(mid); continue
        pin, pout = float(m['pricing'].get('prompt') or 0)*1e6, float(m['pricing'].get('completion') or 0)*1e6
        free = mid.endswith(':free'); base = mid.replace(':free', '')
        rec = dict(id=mid, key=k, name=rows[k]['name'], pin=pin, pout=pout, free=free,
                   tools='tools' in (m.get('supported_parameters') or []), vision='image' in m['architecture']['input_modalities'],
                   ctx=m.get('context_length') or 0, prov=mid.split('/')[0], promo=(base in LIST and not free), r=rows[k])
        ck = (k, free)
        if ck in cands:
            log['duplicate (same model)'].append(f"{mid} vs {cands[ck]['id']}")
            if pin+pout >= cands[ck]['pin']+cands[ck]['pout']: continue
        cands[ck] = rec
    for c in cands.values():
        if c['free']:
            paid = cands.get((c['key'], False)); lp = LIST.get(c['id'].replace(':free', ''))
            c['lin'], c['lout'] = lp if lp else ((paid['pin'], paid['pout']) if paid else (CREF_LO, CREF_LO))
        else: c['lin'] = c['lout'] = None
        c['tier'] = tier_of(c['r']['score'])
    ceff = lambda c: max(PHI*(.75*c['lin']+.25*c['lout']), CREF_LO) if c['free'] else max(.75*c['pin']+.25*c['pout'], CREF_LO)
    n = lambda v: None if v is None else round(v, 6)
    models = [dict(id=c['id'], name=c['name'], prov=c['prov'], tier=c['tier'], score=c['r']['score'], Sx=n(c['r']['S']), P=n(c['r']['P']),
                   Cd=n(c['r']['C']), Ag=n(c['r']['Ag']), V=n(c['r']['V']), Lc=n(c['r']['Lc']), Dm=n(c['r']['Dm']), lin=c['lin'], lout=c['lout'], pin=round(c['pin'], 6), pout=round(c['pout'], 6),
                   ceff=round(ceff(c), 4), free=c['free'], promo=c['promo'], tools=c['tools'], vision=c['vision'], ctx=c['ctx']) for c in cands.values()]
    p75 = {}
    for t in TIERS:
        cs = sorted(ceff(c) for c in cands.values() if c['tier'] == t)
        p75[t] = cs[int(0.75*(len(cs)-1))] if cs else None
    return dict(models=models, n_nous=len(data), n_scored=len(models), log={k: len(v) for k, v in log.items()}, prof=prof, auxspec=auxspec, p75=p75, provider=provider)


def ceff(m, r=.75):
    """Effective cost of a data.json model (same formula as engine.py)."""
    return max(PHI*(r*m['lin']+(1-r)*m['lout']), CREF_LO) if m['free'] else max(r*m['pin']+(1-r)*m['pout'], CREF_LO)


def merge(parts):
    """[(provider, data)] -> a single data set: each model carries `src`, p75 recomputed over the whole set."""
    models, log, n = [], defaultdict(int), 0
    for k, d in parts:
        models += [{**m, 'src': k} for m in d['models']]
        n += d['n_nous']
        for l, v in d['log'].items(): log[l] += v
    p75 = {}
    for t in TIERS:
        cs = sorted(ceff(m) for m in models if m['tier'] == t)
        p75[t] = cs[int(.75*(len(cs)-1))] if cs else None
    return {**parts[0][1], 'models': models, 'p75': p75, 'log': dict(log), 'n_nous': n, 'n_scored': len(models), 'fetched_at': max((d.get('fetched_at') or '' for _, d in parts), default='') or None}
