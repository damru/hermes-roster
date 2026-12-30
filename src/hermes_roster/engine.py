"""Selection engine: weighted quality, cost, aliases, auxiliary slots."""
import math
from collections import defaultdict

CFG = dict(QS=100/60, FLOORS={}, MD=3, DMAX=10, EPS=0.01,
           NOTABLE=math.sqrt(2)*2.5, TOL=1.25)
COST_FLOOR, COST_CEIL = 0.10, 60.0
TORD = []
ORDER = []
DEFAULT_ALIASES = [('small', 25), ('medium', 40), ('deep', 50), ('frontier', 58), ('balanced', 0)]
CFG_VERSION = 2
QF = ['Sx', 'P', 'Cd', 'Ag', 'V', 'Lc', 'Dm']
NQ = len(QF)
ECO, SAT = NQ, NQ+1
import re
PNAME = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
ANAME = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
STAFF_MAX = 5


def check_staff_key(key):
    """A staff mother key: 1 to STAFF_MAX dot-separated segments, each a Hermes name (`PNAME`)."""
    if not isinstance(key, str): raise ValueError('staff: key = string expected')
    segs = key.split('.')
    if not 1 <= len(segs) <= STAFF_MAX or any(not PNAME.match(s) for s in segs):
        raise ValueError(f'staff: {key} = 1..{STAFF_MAX} dot-separated segments, each [a-z0-9][a-z0-9_-]*')


def check_staff(s):
    """The weights file's `staff` section: mother keys (`check_staff_key`), each an optional `{weights, sat}` entry like an auxiliary slot's (the `default` preset by default). A key may not extend another."""
    if s is None: return {}
    if not isinstance(s, dict): raise ValueError('staff: object expected')
    for k, e in s.items():
        check_staff_key(k)
        if e is not None and not isinstance(e, dict): raise ValueError(f'staff: {k} = object expected')
    ks = sorted(s)
    for a, b in zip(ks, ks[1:]):
        if b.startswith(a + '.'): raise ValueError(f'staff: {a} is extended by {b}')
    return {k: (e or {}) for k, e in s.items()}
DEFAULT_AUX = ['vision', 'compression', 'skills_hub', 'approval', 'review', 'mcp', 'title_generation', 'memory_query_rewrite', 'tts_audio_tags', 'triage_specifier',
               'kanban_decomposer', 'profile_describer', 'goal_judge', 'curator', 'monitor', 'background_review', 'moa_reference', 'moa_aggregator']
GENERIC_AUX = [.2, .3, .2, .3, .75, 25, 40]
PROFILE_SPECS = {
    'ada': [0.6, 0.1, 0.2, 0.7],
    'dewey': [0.5, 0.3, 0.1, 0.6],
    'domo': [0.1, 0.2, 0.5, 0.55],
    'hopper': [0.4, 0.2, 0.3, 0.7],
    'jan': [0.2, 0.6, 0.1, 0.65],
    'dieter': [0.2, 0.4, 0.2, 0.55],
    'default': [0.1, 0.6, 0.2, 0.7],
}
AUX_SPECS = {
    'vision': [0.6, 0.1, 0.1, 0.2, 0.75, 25, 48],
    'web_extract': [0.3, 0.3, 0.3, 0.1, 0.95, 25, 40],
    'compression': [0.5, 0, 0.1, 0.4, 0.95, 25, 40],
    'skills_hub': [0.1, 0.2, 0.5, 0.2, 0.75, 25, 48],
    'approval': [0.2, 0.4, 0.1, 0.3, 0.75, 40, 48],
    'mcp': [0, 0.2, 0.6, 0.2, 0.75, 40, 48],
    'title_generation': [0, 0.5, 0, 0.5, 0.6, 25, 40],
    'tts_audio_tags': [0.1, 0.4, 0, 0.5, 0.6, 25, 40],
    'triage_specifier': [0.4, 0.3, 0.1, 0.2, 0.75, 25, 40],
    'kanban_decomposer': [0.1, 0.2, 0.5, 0.2, 0.75, 25, 48],
    'profile_describer': [0, 0.4, 0, 0.6, 0.6, 25, 40],
    'curator': [0.4, 0.4, 0, 0.2, 0.75, 25, 40],
    'monitor': [0, 0.2, 0.2, 0.6, 0.75, 25, 40],
    'review': [0.5, 0.2, 0.2, 0.1, 0.75, 40, 52],
    'memory_query_rewrite': [0, 0.4, 0, 0.6, 0.6, 25, 40],
    'goal_judge': [0.4, 0.3, 0.1, 0.2, 0.75, 40, 48],
    'background_review': [0.2, 0.2, 0.3, 0.3, 0.95, 40, 48],
    'moa_reference': [0.5, 0.3, 0.1, 0.1, 0.75, 40, 52],
    'moa_aggregator': [0.5, 0.2, 0.2, 0.1, 0.75, 50, 56],
}

PRESETS = {
    'default': {'weights': [1, 1, 0.2, 0.3, 0.2, 0.3, 0.1, 0.3], 'desc': 'Kind-of coordinator: balanced quality, no axis dominates — the reference profile.'},
    'assistant': {'weights': [0.6, 0.8, 0.3, 0.5, 0.3, 0.4, 0.3, 0.5], 'desc': 'Everyday help: balanced axes with economy up — cheap wins ties.'},
    'coding': {'weights': [0.8, 0.3, 1, 0.6, 0.1, 0.3, 0, 0.35], 'desc': 'Code first: coding leads, reasoning and agents support; price is secondary.'},
    'intern': {'weights': [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.95], 'desc': 'Cheapest possible: economy maxes out, quality axes flat — price decides, quality breaks ties.'},
    'researcher': {'weights': [1, 0.4, 0.3, 0.8, 0.3, 0.9, 0.7, 0.25], 'desc': 'Deep work: reasoning and long context lead, agents/search and domains support.'},
    'writer': {'weights': [0.5, 1, 0, 0.2, 0.2, 0.5, 1, 0.3], 'desc': 'Prose first: human preference and writing domains lead; light reasoning support.'},
}

def legacy_w(w, vis):
    """[s, p, a, eco] -> [reasoning, preference, coding, agents, vision, long context, domains, eco]; vision replaces reasoning for the vision slot."""
    return [0, w[1], 0, w[2], w[0], 0, 0, w[3]] if vis else [w[0], w[1], 0, w[2], 0, 0, 0, w[3]]


def r6(x): return math.floor(x*1e6 + 0.5)/1e6
def rd4(x): return math.floor(x*1e4 + 0.5)/1e4


class Engine:
    def __init__(self, data, free_only=()):
        """`free_only`: provider names (`src`) whose paid models stay out of the analysis — a free-only provider contributes its free models alone."""
        fo = set(free_only or ())
        self.PW, self.AUX, self.M = {k: list(v) for k, v in PROFILE_SPECS.items()}, AUX_SPECS, [dict(m) for m in data['models'] if m['free'] or m.get('src') not in fo]
        self.by_offer = defaultdict(list)
        for m in self.M: self.by_offer[(m['name'], m['free'])].append(m)
        self.set_aliases(DEFAULT_ALIASES)

    def set_aliases(self, pairs):
        """Alias ladder, as `[(id, floor)]` or alias dicts with optional `weights`: updates TORD/ORDER/FLOORS (module state), recomputes each model's band and the cost P75 per band.
        An alias with a floor of 0 is not a band: it takes the best model of the whole catalog for its weights (the profile's unless it sets its own), outside the minimum gap, which only orders the bands."""
        l = sorted(((a['id'], a['floor'], a.get('weights'), a.get('sat'), a.get('min_cost'), a.get('max_cost')) if isinstance(a, dict) else (a[0], a[1], None, None, None, None) for a in pairs), key=lambda a: a[1])
        TORD[:] = [a[0] for a in l]; ORDER[:] = TORD[::-1]
        fl = {a[0]: a[1] for a in l}
        CFG['FLOORS'].clear(); CFG['FLOORS'].update(fl)
        self.ALIAS_W = {a[0]: a[2] for a in l if a[2]}
        self.ALIAS_B = {a[0]: {'sat': a[3], 'mn': a[4], 'mx': a[5]} for a in l if a[3] is not None or a[4] is not None or a[5] is not None}
        bands = [a for a in l if a[1] > 0]
        for m in self.M:
            m['tier'] = bands[0][0] if bands else None
            for a, fl, *_ in bands:
                if m['score'] >= fl: m['tier'] = a
        self.P75 = {}
        for t in TORD:
            cs = sorted(self.ceff(m, .75) for m in self.M if m['tier'] == t)
            self.P75[t] = cs[math.floor(.75*(len(cs)-1))] if cs else None

    @staticmethod
    def qtask(m, w):
        num = den = 0
        for x, f in zip(w, QF):
            v = m.get(f)
            if v is not None and x > 0: num += x*v; den += x
        return num/den if den else 0.0

    @staticmethod
    def ceff(m, r):
        if m['free']: return COST_FLOOR
        return max(r*m['pin'] + (1-r)*m['pout'], COST_FLOOR)

    @staticmethod
    def rawc(m, r): return 0 if m['free'] else r*m['pin'] + (1-r)*m['pout']

    @staticmethod
    def ef(c): return max(0, min(1, 1 - math.log(c/COST_FLOOR)/math.log(COST_CEIL/COST_FLOOR)))

    @staticmethod
    def dominated(e, ev):
        return any(o is not e and o['q'] >= e['q'] and o['co'] <= e['co'] and (o['q'] > e['q'] or o['co'] < e['co'])
                   and ((o['q']-e['q']) > CFG['NOTABLE'] or e['co'] > CFG['TOL']*o['co']) for o in ev)

    @staticmethod
    def plateau(top, ev):
        return [e for e in ev if e is not top and (top['q']-e['q']) <= CFG['NOTABLE'] and e['co'] <= CFG['TOL']*top['co']]

    def evaluate(self, pool, qfn, al, r, cap=None):
        ev = []
        for m in pool:
            q = qfn(m)
            if q is None: continue
            co, qr = self.ceff(m, r), q
            if cap is not None: q = min(q, cap)
            ev.append(dict(m=m, q=q, qr=qr, co=co, raw=self.rawc(m, r), S=al*(q*CFG['QS'])/100 + (1-al)*self.ef(co)))
        if not ev: return []
        qmax = max(e['q'] for e in ev)
        ev = [e for e in ev if qmax - e['q'] <= CFG['DMAX']]
        ev = [e for e in ev if not self.dominated(e, ev)]
        ev.sort(key=lambda e: -e['S'])
        top = ev[0]
        tie = sorted((e for e in ev if top['S'] - e['S'] < CFG['EPS']), key=lambda e: (e['raw'], e['m']['id']))
        if len(tie) > 1:
            t0 = tie[0]; ev.remove(t0); ev.insert(0, t0)
        return ev

    def in_cost(self, t, m):
        """True when the model's effective cost sits inside the alias's own bounds (no bound means no filter)."""
        b = getattr(self, 'ALIAS_B', {}).get(t) or {}
        c = self.ceff(m, .75)
        return (b.get('mn') is None or c >= b['mn']) and (b.get('mx') is None or c <= b['mx'])

    def tier_pool(self, t, qw):
        i, out = TORD.index(t), []
        for m in self.M:
            q = self.qtask(m, qw)
            if q is None or q < CFG['FLOORS'][t] - CFG['MD'] or not self.in_cost(t, m): continue
            ci = TORD.index(m['tier'])
            if ci == i or (ci == i+1 and self.P75[t] is not None and self.ceff(m, .75) <= self.P75[t]) or ci == i-1: out.append(m)
        return out

    @staticmethod
    def joint(evs, sep, order=None):
        order = ORDER if order is None else order
        n = len(order); f = [dict() for _ in order]
        for i in range(n-1, -1, -1):
            for k, e in enumerate(evs[order[i]]):
                if i == n-1: f[i][k] = (r6(e['S']), None); continue
                best = None
                for k2, (val, _) in f[i+1].items():
                    if e['q'] - evs[order[i+1]][k2]['q'] >= sep:
                        cand = r6(val + e['S'])
                        if best is None or cand > best[0]: best = (cand, k2)
                if best: f[i][k] = best
        if not f[0]: return None
        tstar = max(v[0] for v in f[0].values())
        suf = [0]*(n+1)
        for i in range(n-1, -1, -1): suf[i] = suf[i+1] + max(e['S'] for e in evs[order[i]])
        sols = []

        def rec(i, prev, acc, chain):
            if i == n: sols.append(list(chain)); return
            for e in evs[order[i]]:
                if prev and prev['q'] - e['q'] < sep: continue
                if acc + e['S'] + suf[i+1] < tstar - CFG['EPS']: continue
                chain.append(e); rec(i+1, e, acc + e['S'], chain); chain.pop()
        rec(0, None, 0, [])
        ok = [c for c in sols if sum(e['S'] for e in c) >= tstar - CFG['EPS']]
        if not ok: return None

        def dom_count(c):
            return sum(1 for i, e in enumerate(c) if any(o is not e and o['q'] >= e['q'] and o['raw'] <= e['raw']
                                                         and (o['q'] > e['q'] or o['raw'] < e['raw']) for o in evs[order[i]]))
        best = min(ok, key=lambda c: (dom_count(c), -r6(sum(e['S'] for e in c)), sum(e['raw'] for e in c)))
        return dict(zip(order, best))

    def compute_profile(self, w, sep):
        qw, al = w[:NQ], 1 - w[ECO]
        bands = [t for t in ORDER if CFG['FLOORS'][t] > 0]
        evs = {t: self.evaluate(self.tier_pool(t, qw), lambda m: self.qtask(m, qw), al, .75) for t in bands}
        ind = {t: (evs[t][0] if evs[t] else None) for t in bands}
        chosen = self.joint(evs, sep, bands) if sep > 0 and len(bands) > 1 and all(evs[t] for t in bands) else None
        fail = sep > 0 and len(bands) > 1 and not chosen
        if chosen:
            for t in bands: evs[t] = [chosen[t]] + [e for e in evs[t] if e is not chosen[t]]
        out = {}
        for t in bands:
            top = evs[t][0] if evs[t] else None
            if not top: out[t] = None; continue
            i = ind[t]
            moved = 'same' if (i is None or top['m']['name'] == i['m']['name']) else ('up' if top['q'] > i['q'] else 'down')
            out[t] = dict(m=top['m'], q=top['q'], co=top['co'], moved=moved, ind=dict(name=i['m']['name'], q=i['q']) if i else None, sepfail=fail)
        for t in ORDER:
            if CFG['FLOORS'][t] > 0: continue
            top = self.compute_open(t, w)
            out[t] = dict(m=top['m'], q=top['q'], co=top['co'], moved='same', ind=None, sepfail=False) if top else None
        return out

    def compute_open(self, t, w):
        """The alias with a floor of 0: the model that maximises S over the whole catalog, scored with the alias weights when it has some (the profile's otherwise), with no band and no minimum gap. The alias's own `sat`, `min_cost` and `max_cost` apply."""
        a = (getattr(self, 'ALIAS_B', {}) or {}).get(t) or {}
        aw = (getattr(self, 'ALIAS_W', {}) or {}).get(t) or w
        qw, al = aw[:NQ], 1 - aw[ECO]
        pool = [m for m in self.M if m['score'] is not None and self.in_cost(t, m)]
        ev = self.evaluate(pool, lambda m: self.qtask(m, qw), al, .75, a.get('sat'))
        return ev[0] if ev else None

    def compute_aux(self, slot, w, spec=None):
        """The model elected for an auxiliary slot, or for a staff mother key (`spec` = GENERIC_AUX): same weights/sat mechanics, a fallback from another publisher."""
        sp = spec or self.spec_of(slot); r, fl, qw, al = sp[4], sp[5], w[:NQ], 1 - w[ECO]

        def ok(m):
            if m['score'] < fl: return False
            if slot == 'vision' and not m['vision']: return False
            if slot in ('mcp', 'skills_hub', 'kanban_decomposer') and not m['tools']: return False
            if slot == 'compression' and m['ctx'] < 128000: return False
            if slot in ('approval', 'mcp') and m['free']: return False
            return True
        pool = [m for m in self.M if ok(m)]
        score = lambda ms: self.evaluate(ms, lambda m: self.qtask(m, qw), al, r, w[SAT])
        ev = score(pool)
        if not ev: return None
        top = ev[0]; plat = self.plateau(top, ev)
        flipped = score([m for m in pool if m['free'] != top['m']['free'] and m['prov'] != top['m']['prov']])
        other = lambda e: e['m']['prov'] != top['m']['prov']
        fb = (flipped[0] if flipped else None) or next((e for e in plat if other(e)), None) or next((e for e in ev[1:] if other(e)), None)
        return dict(m=top['m'], q=top['qr'], co=top['co'], twins=[t for t in self.twins(top['m']) if ok(t)], fb=fb['m']['name'] if fb else None, fb_id=fb['m']['id'] if fb else None, fb_src=fb['m'].get('src') if fb else None)

    def twins(self, m):
        """The same model (same name, free or paid) at another provider for the very same prices, in data order. A different price (promotion, tier) makes it another offer, not a twin."""
        price = lambda x: (round(x['pin'], 6), round(x['pout'], 6))
        return [t for t in self.by_offer[(m['name'], m['free'])] if t is not m and t.get('src') != m.get('src') and price(t) == price(m)]

    def spec_of(self, id): return self.AUX.get(id, GENERIC_AUX)

    @staticmethod
    def lam_of(al):
        """Quality points accepted in exchange for a price doubling, for the quality share al = 1 - economy."""
        return 100*(1-al)/(al*math.log2(COST_CEIL/COST_FLOOR)*CFG['QS'])

    def add_profiles(self, names):
        """Uncalibrated Hermes profile: gets the weights of the "default" profile."""
        for n in names:
            if n not in self.PW: self.PW[n] = list(self.PW['default'])

    @staticmethod
    def _rescale(w):
        m = max(w[:NQ], default=0)
        return [x/m for x in w[:NQ]] + list(w[NQ:]) if m > 0 else list(w)

    def def_w(self, k, id):
        """Default weights of a profile ('p': its own calibration, else the `default` preset), an auxiliary slot ('a') or a staff key ('e': the `default` preset)."""
        if k == 'p':
            if id == 'default' or id not in PROFILE_SPECS: return list(PRESETS['default']['weights'])
            s, p, a, al = self.PW[id]; q = s+p+a
            return self._rescale(legacy_w([s/q, p/q, a/q, 1-al], False))
        if k == 'e': return list(PRESETS['default']['weights']) + [GENERIC_AUX[6]]
        sp = self.spec_of(id)
        return self._rescale(legacy_w(sp, k == 'a' and id == 'vision')) + [sp[6]]

    def config_to_custom(self, cfg):
        if not isinstance(cfg, dict): raise ValueError('config: JSON object expected')
        if cfg.get('version') not in (CFG_VERSION, 1): raise ValueError(f'config: version {CFG_VERSION} expected')
        hp = cfg.get('hermes_profiles')
        if hp is not None:
            if not isinstance(hp, list): raise ValueError('hermes_profiles: list expected')
            for p in hp:
                if not (isinstance(p, dict) and isinstance(p.get('name'), str) and PNAME.match(p['name'])): raise ValueError('hermes_profiles: invalid name')
            self.add_profiles([p['name'] for p in hp])
        delta = 3.5 if cfg.get('delta') is None else float(cfg['delta'])
        if not 0 <= delta <= 6: raise ValueError('delta out of range 0..6')
        custom = {}
        aux_list = list(DEFAULT_AUX)
        if cfg.get('aux') is not None:
            if not isinstance(cfg['aux'], dict): raise ValueError('aux: object expected')
            aux_list = list(cfg['aux'])
        for kind, section, known in (('p', cfg.get('profiles'), self.PW), ('a', cfg.get('aux'), None)):
            for id, e in (section or {}).items():
                if (id not in known) if kind == 'p' else not ANAME.match(id): raise ValueError(('unknown profile: ' if kind == 'p' else 'invalid slot name: ') + id)
                w = e.get('weights') if isinstance(e, dict) else None
                good = lambda w: isinstance(w, list) and not any(isinstance(x, bool) or not isinstance(x, (int, float)) or not x >= 0 for x in w)
                if cfg.get('version') == 1 and good(w) and len(w) == 4: w = legacy_w(w, kind == 'a' and id == 'vision')
                if not good(w) or len(w) != NQ+1 or any(x > 1 for x in w): raise ValueError(f'{id}: weights = {NQ+1} numbers in 0..1')
                if sum(w[:NQ]) <= 0: raise ValueError(f'{id}: quality weights sum to zero')
                if w[ECO] > 0.95: raise ValueError(f'{id}: economy weight out of range 0..0.95')
                n = list(w)
                if kind == 'a':
                    sat = self.spec_of(id)[6] if e.get('sat') is None else float(e['sat'])
                    if not 25 <= sat <= 60: raise ValueError(f'{id}: sat out of range 25..60')
                    n.append(sat)
                d = self.def_w(kind, id)
                if any(abs(x-y) > 0.0005 for x, y in zip(n, d)): custom[f'{kind}:{id}'] = n
        alias_list, has_free = [dict(id=a, floor=f) for a, f in DEFAULT_ALIASES], True
        if cfg.get('aliases') is not None:
            if not isinstance(cfg['aliases'], dict): raise ValueError('aliases: object expected')
            has_free, alias_list = 'free' in cfg['aliases'], []
            for id, e in cfg['aliases'].items():
                if not ANAME.match(id): raise ValueError(f'invalid alias: {id}')
                if id == 'free': continue
                fl = e.get('floor') if isinstance(e, dict) else None
                if isinstance(fl, bool) or not isinstance(fl, (int, float)) or not 0 <= fl <= 100: raise ValueError(f'{id}: floor = number 0..100')
                if fl > 0 and any(a['floor'] == fl for a in alias_list): raise ValueError(f'{id}: floor already taken')
                a = dict(id=id, floor=fl)
                w = e.get('weights') if isinstance(e, dict) else None
                if w is not None:
                    if not (isinstance(w, list) and len(w) == NQ+1 and all(not isinstance(x, bool) and isinstance(x, (int, float)) and 0 <= x <= 1 for x in w)): raise ValueError(f'{id}: weights = {NQ+1} numbers in 0..1')
                    if sum(w) <= 0: raise ValueError(f'{id}: weights sum to zero')
                    a['weights'] = [float(x) for x in w]
                for key, lo, hi in (('sat', 0, 100), ('min_cost', 0, COST_CEIL), ('max_cost', 0, COST_CEIL)):
                    v = e.get(key) if isinstance(e, dict) else None
                    if v is None: continue
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi: raise ValueError(f'{id}: {key} = number {lo}..{hi}')
                    a[key] = float(v)
                if a.get('min_cost') is not None and a.get('max_cost') is not None and a['min_cost'] > a['max_cost']: raise ValueError(f'{id}: min_cost above max_cost')
                alias_list.append(a)
        staff = check_staff(cfg.get('staff'))
        for id, e in staff.items():
            w = e.get('weights')
            if w is not None:
                if not (isinstance(w, list) and not any(isinstance(x, bool) or not isinstance(x, (int, float)) or not x >= 0 for x in w)) or len(w) != NQ+1 or any(x > 1 for x in w): raise ValueError(f'staff.{id}: weights = {NQ+1} numbers in 0..1')
                if sum(w[:NQ]) <= 0: raise ValueError(f'staff.{id}: quality weights sum to zero')
                if w[ECO] > 0.95: raise ValueError(f'staff.{id}: economy weight out of range 0..0.95')
            sat = e.get('sat')
            if sat is not None and (isinstance(sat, bool) or not isinstance(sat, (int, float)) or not 25 <= sat <= 60): raise ValueError(f'staff.{id}: sat out of range 25..60')
            d = self.def_w('e', id)
            n = (list(w) if w is not None else list(d[:NQ+1])) + [float(sat) if sat is not None else d[SAT]]
            if any(abs(x-y) > 0.0005 for x, y in zip(n, d)): custom[f'e:{id}'] = n
        return custom, delta, aux_list, alias_list, has_free, list(staff)

    def custom_to_config(self, custom, delta, hp, aux_list, aliases, staff=None):
        """Canonical weights file (version 2) built from the custom weights; the full list of slots and aliases is written out, plus the staff keys (a mother key: weights and sat, like an auxiliary slot)."""
        alias_list, has_free = aliases
        c = dict(version=CFG_VERSION, delta=float(delta), aliases={}, profiles={}, aux={})
        if has_free: c['aliases']['free'] = {}
        for a in sorted(alias_list, key=lambda x: x['floor']):
            e = {'floor': a['floor']}
            if a.get('weights'): e['weights'] = [rd4(x) for x in a['weights']]
            for key in ('sat', 'min_cost', 'max_cost'):
                if a.get(key) is not None: e[key] = a[key]
            c['aliases'][a['id']] = e
        if hp: c['hermes_profiles'] = hp
        for key in sorted(custom):
            k, id = key.split(':', 1)
            if k == 'p': c['profiles'][id] = {'weights': [rd4(x) for x in custom[key][:NQ+1]]}
        for id in aux_list:
            w = custom.get('a:'+id) or self.def_w('a', id)
            c['aux'][id] = {'weights': [rd4(x) for x in w[:NQ+1]], 'sat': round(w[SAT])}
        for id in staff or []:
            w = custom.get('e:'+id) or self.def_w('e', id)
            if not isinstance(w, list) or len(w) <= SAT: raise ValueError(f'staff.{id}: weights = {NQ+1} numbers in 0..1')
            c.setdefault('staff', {})[id] = {'weights': [rd4(x) for x in w[:NQ+1]], 'sat': round(w[SAT])}
        return c

    def best_free(self, w):
        best = None
        for m in self.M:
            if not m['free']: continue
            q = self.qtask(m, w[:NQ])
            if q is not None and (best is None or q > best[1]): best = (m, q)
        return dict(id=best[0]['id'], src=best[0].get('src'), name=best[0]['name'], free=True, q=rd4(best[1]), cost=rd4(self.ceff(best[0], .75))) if best else None

    def run_selection(self, cfg):
        custom, delta, aux_list, alias_list, has_free, staff = self.config_to_custom(cfg or {'version': CFG_VERSION})
        self.set_aliases(alias_list)
        W = lambda k, id: custom.get(f'{k}:{id}') or self.def_w(k, id)
        card = lambda e: dict(id=e['m']['id'], src=e['m'].get('src'), name=e['m']['name'], free=bool(e['m']['free']), q=rd4(e['q']), cost=rd4(e['co']))
        out = dict(delta=delta, aliases=(['free'] if has_free else []) + list(TORD), profiles={}, auxiliary={}, customized=list(custom), staff={})
        for id in self.PW:
            r = self.compute_profile(W('p', id), delta)
            out['profiles'][id] = {t: (dict(card(r[t]), moved=r[t]['moved']) if r[t] else None) for t in ORDER}
            if has_free: out['profiles'][id]['free'] = self.best_free(W('p', id))
        for id in aux_list:
            r = self.compute_aux(id, W('a', id))
            out['auxiliary'][id] = dict(id=r['m']['id'], src=r['m'].get('src'), name=r['m']['name'], free=bool(r['m']['free']), q=rd4(r['q']), cost=rd4(r['co']), fallback=r['fb'], fallback_id=r['fb_id'], fallback_src=r['fb_src'],
                chain=[dict(id=t['id'], src=t.get('src'), name=t['name']) for t in r['twins']] + ([dict(id=r['fb_id'], src=r['fb_src'], name=r['fb'])] if r['fb_id'] else [])) if r else None
        for id in staff:
            r = self.compute_aux(id, W('e', id), GENERIC_AUX)
            out['staff'][id] = dict(id=r['m']['id'], src=r['m'].get('src'), name=r['m']['name'], free=bool(r['m']['free']), q=rd4(r['q']), cost=rd4(r['co']), fallback=r['fb'], fallback_id=r['fb_id'], fallback_src=r['fb_src']) if r else None
        return out
