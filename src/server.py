"""Local HTTP API for roster: the Python engine computes, the page only displays (`roster serve`)."""
import json
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from engine import COST_CEIL, COST_FLOOR, DEFAULT_ALIASES, DEFAULT_AUX, ECO, GENERIC_AUX, NQ, PNAME, PROFILE_SPECS, Engine
from providers import PROVIDERS
from store import atomic_json, data_path, snapshot_path
import store

MAX_BODY = 1 << 20


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Api:
    """API routes; `handle` is pure (no socket), so it can be tested without a server.

    `merged(providers)` returns the providers' merged data, `hermes_info()` the detected profiles and slots,
    `pick(v)` validates a list of providers, `apply(res, profiles, dry_run, progress)` previews or writes a selection to Hermes, `remove(doc)` removes an alias or slot from the Hermes configs. A write runs in a background job (`POST /api/apply` returns its id, `GET /api/job/<id>` its progress): it takes about a second per setting.
    """

    def __init__(self, merged, hermes_info, pick, weights_path, page_path, apply=None, remove=None, refresh=None, scores=None):
        self.merged, self.hermes_info, self.pick, self.apply_fn, self.remove_fn, self.refresh_fn, self.scores_fn = merged, hermes_info, pick, apply, remove, refresh, scores
        self.weights_path, self.page_path = Path(weights_path), Path(page_path)
        self.jobs = {}
        self.snapshot = snapshot_path(weights_path)
        self.autopilot_path = self.weights_path.with_name('autopilot.json')
        self.lock = threading.RLock()

    def handle(self, method, path, body=b''):
        """(status, content-type, bytes) for a request; any validation error becomes a JSON 400. Holds the engine lock: the scheduler thread of the autopilot shares the alias ladder with the page."""
        with self.lock:
            return self._handle(method, path, body)

    def _handle(self, method, path, body=b''):
        try:
            if method == 'GET' and path == '/':
                return 200, 'text/html; charset=utf-8', self.page_path.read_bytes()
            if method == 'GET' and path == '/api/state':
                return self.reply(self.state())
            if method == 'GET' and path.startswith('/api/job/'):
                if path[9:] not in self.jobs: raise ApiError(404, 'unknown job')
                return self.reply(self.jobs[path[9:]])
            if method == 'GET' and path == '/api/snapshot':
                cfg = self.applied()
                return self.reply({'ok': True, 'cfg': cfg} if cfg else {'ok': False, 'out': 'no saved snapshot yet'})
            if method == 'POST' and path in ('/api/bundle', '/api/config', '/api/save', '/api/apply', '/api/remove', '/api/refresh', '/api/refresh-scores', '/api/autopilot'):
                if len(body) > MAX_BODY: raise ApiError(413, 'request body too large')
                doc = json.loads(body or b'{}')
                if not isinstance(doc, dict): raise ApiError(400, 'JSON object expected')
                return self.reply({'/api/bundle': self.bundle, '/api/config': self.parse_config, '/api/save': self.save, '/api/apply': self.apply, '/api/remove': self.remove, '/api/refresh': self.refresh, '/api/refresh-scores': self.refresh_scores, '/api/autopilot': self.set_autopilot}[path](doc))
            raise ApiError(404, 'unknown route')
        except ApiError as e:
            return self.reply({'error': str(e)}, e.status)
        except RuntimeError as e:
            return self.reply({'error': str(e)}, 502)
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as e:
            return self.reply({'error': str(e) or type(e).__name__}, 400)

    @staticmethod
    def reply(obj, status=200):
        return status, 'application/json', json.dumps(obj, ensure_ascii=False).encode('utf-8')

    def saved(self):
        return json.loads(self.weights_path.read_text(encoding='utf-8')) if self.weights_path.is_file() else None

    def applied(self):
        """Weights used by the last write to Hermes, or None."""
        return json.loads(self.snapshot.read_text(encoding='utf-8')) if self.snapshot.is_file() else None

    def remove(self, doc):
        if not self.remove_fn: raise ApiError(404, 'removing from Hermes is not available')
        return self.remove_fn(doc)

    def provider_info(self):
        """Per provider: label, source sentence, platform site, catalog URL and whether its data file exists."""
        return {k: {'label': p.label, 'source': p.source, 'platform': p.platform, 'url': p.url, 'ready': data_path(k).is_file()} for k, p in PROVIDERS.items()}

    def refresh(self, doc):
        """Downloads and rebuilds the data of the given providers (`providers`: list of names), then returns the new `provider_info`. 404 when the server cannot refresh."""
        if not self.refresh_fn: raise ApiError(404, 'refreshing is not available')
        names = doc.get('providers')
        if not isinstance(names, list) or not names or any(n not in PROVIDERS for n in names): raise ApiError(400, 'providers: list of known provider names expected')
        out = self.refresh_fn(names)
        return {'ok': True, 'out': out, 'provider_info': self.provider_info()}

    def refresh_scores(self, doc):
        """Rewrites the LLM Stats scores from their API and rebuilds the data of the providers that have some, then returns the new `provider_info`. 404 when the server cannot refresh."""
        if not self.scores_fn: raise ApiError(404, 'refreshing the scores is not available')
        return {'ok': True, 'out': self.scores_fn(), 'provider_info': self.provider_info()}

    def state(self):
        """What the page needs before any computation: providers, Hermes detection, saved weights, defaults, the cost constants of the economy formula and the autopilot settings."""
        return {'providers': list(PROVIDERS), 'hermes': self.hermes_info(), 'saved': self.saved(), 'applied': self.applied(), 'weights_file': self.weights_path.name,
                'constants': {'cost_floor': COST_FLOOR, 'cost_ceil': COST_CEIL},
                'provider_info': self.provider_info(),
                'autopilot': self.autopilot(),
                'defaults': {'generic_aux': GENERIC_AUX, 'aux': DEFAULT_AUX, 'aliases': [{'id': a, 'floor': f} for a, f in DEFAULT_ALIASES]}}

    AP_MIN, AP_MAX = 15, 1440

    def autopilot(self):
        """The autopilot settings and its last pass: {enabled, minutes, profiles, providers, last_run, last_result, next_run}; off by default, every 60 minutes, on the default profile and every provider."""
        st = {'enabled': False, 'minutes': 60, 'profiles': ['default'], 'providers': [], 'last_run': None, 'last_result': '', 'last_selection': ''}
        if self.autopilot_path.is_file():
            try: st.update(json.loads(self.autopilot_path.read_text(encoding='utf-8')) or {})
            except (OSError, ValueError): pass
        st['minutes'] = max(self.AP_MIN, min(self.AP_MAX, int(st.get('minutes') or 60)))
        st['next_run'] = (st.get('last_run') or 0) + st['minutes']*60
        return st

    def set_autopilot(self, doc):
        """Saves the autopilot settings: `enabled`, `minutes` (15 to 1440), `profiles` (Hermes profile names written at each pass) and `providers`."""
        st = self.autopilot()
        if 'enabled' in doc: st['enabled'] = bool(doc['enabled'])
        if doc.get('minutes') is not None:
            m = doc['minutes']
            if isinstance(m, bool) or not isinstance(m, (int, float)) or not self.AP_MIN <= m <= self.AP_MAX: raise ApiError(400, f'minutes: number {self.AP_MIN}..{self.AP_MAX}')
            st['minutes'] = int(m)
        if doc.get('profiles') is not None:
            p = doc['profiles']
            if not (isinstance(p, list) and p and all(isinstance(x, str) and PNAME.match(x) for x in p)): raise ApiError(400, 'profiles: list of Hermes profile names')
            st['profiles'] = p
        if doc.get('providers') is not None: st['providers'] = self.pick(doc['providers'])
        if st['enabled'] and not (self.apply_fn and self.refresh_fn): raise ApiError(404, 'the autopilot needs the write and refresh handlers')
        atomic_json(self.autopilot_path, st)
        return {'ok': True, 'autopilot': self.autopilot()}

    def run_autopilot(self):
        """One autopilot pass: rebuild the provider data from the local LLM Stats file, then write the last saved plan to the Hermes profiles. The LLM Stats API is never called (`refresh-scores`): a pass every 15 minutes would burn the daily quota, the scores file comes from the scheduled job. The write is skipped when the selection did not change since the previous pass."""
        st = self.autopilot()
        out = []
        try:
            cfg = self.saved()
            if not cfg: raise ApiError(400, 'no saved weights: save the plan once before enabling the autopilot')
            names = st['providers'] or cfg.get('providers') or list(PROVIDERS)
            if self.refresh_fn:
                try: self.refresh_fn(names); out.append('data rebuilt')
                except RuntimeError as e: out.append(f'data not rebuilt: {e}')
            age = self.scores_age()
            if age is not None: out.append(f'scores file {age} day(s) old')
            hp = self.clean_profiles(cfg.get('hermes_profiles'))
            res = self.engine_for(names, hp).run_selection({**cfg, 'providers': names})
            key = json.dumps([res['aliases'], res['profiles'], res['auxiliary']], sort_keys=True)
            if key == st.get('last_selection'):
                out.append('selection unchanged: nothing written')
            else:
                self.apply_fn(res, st['profiles'], False)
                st['last_selection'] = key
                out.append('written to ' + ', '.join(st['profiles']))
        except Exception as e:
            out.append('failed: ' + (str(e) or type(e).__name__))
        st['last_run'] = time.time()
        st['last_result'] = time.strftime('%Y-%m-%d %H:%M') + ' · ' + ' · '.join(x for x in out if x)[:2000]
        atomic_json(self.autopilot_path, st)
        return st

    def scores_age(self):
        """Whole days since the local LLM Stats file was last written, or None when it is missing."""
        p = store.DATA/'llmstats.json'
        return int((time.time() - p.stat().st_mtime) // 86400) if p.is_file() else None

    def tick(self):
        """Runs one autopilot pass when it is enabled and its period elapsed; True when it ran. Takes the engine lock, so a pass never interleaves with a page request."""
        with self.lock:
            st = self.autopilot()
            if not st['enabled'] or time.time() < st['next_run']: return False
            self.run_autopilot()
            return True

    @staticmethod
    def clean_profiles(hp):
        if hp is None: return []
        if not isinstance(hp, list): raise ValueError('hermes_profiles: list expected')
        if not all(isinstance(p, dict) and isinstance(p.get('name'), str) and PNAME.match(p['name']) for p in hp): raise ValueError('hermes_profiles: invalid name')
        return [{'name': p['name'], 'description': str(p.get('description') or '')[:300]} for p in hp]

    def engine_for(self, providers, hp):
        eng = Engine(self.merged(self.pick(providers or ['nous'])))
        eng.add_profiles([p['name'] for p in hp])
        return eng

    def parse_config(self, doc):
        cfg = doc.get('config')
        providers = doc.get('providers') or (cfg or {}).get('providers') or (cfg or {}).get('provider') or ['nous']
        hp = self.clean_profiles((cfg or {}).get('hermes_profiles'))
        eng = self.engine_for(providers, hp)
        custom, delta, aux_list, alias_list, has_free = eng.config_to_custom(cfg)
        return {'custom': custom, 'delta': delta, 'hermes_profiles': hp, 'aux': aux_list, 'providers': self.pick(providers),
                'aliases': {'list': alias_list, 'free': has_free}}

    def save(self, doc):
        cfg = doc.get('config')
        self.parse_config({'config': cfg})
        atomic_json(self.weights_path, cfg)
        return {'ok': True, 'path': str(self.weights_path)}

    def apply(self, doc):
        """Previews (default) or writes the selection of `config` to the given Hermes profiles (all detected ones when none are given). Only an explicit `dry_run: false` writes."""
        if not self.apply_fn: raise ApiError(404, 'applying to Hermes is not available')
        cfg = doc.get('config')
        providers = self.pick(doc.get('providers') or (cfg or {}).get('providers') or ['nous'])
        hp = self.clean_profiles((cfg or {}).get('hermes_profiles'))
        profiles = doc.get('profiles') or [p['name'] for p in self.hermes_info()['profiles']] or ['default']
        if not (isinstance(profiles, list) and all(isinstance(p, str) and PNAME.match(p) for p in profiles)): raise ValueError('profiles: invalid name')
        res = self.engine_for(providers, hp).run_selection({**cfg, 'providers': providers})
        if doc.get('dry_run') is not False: return self.apply_fn(res, profiles, True)
        return self.start_job(res, profiles, cfg)

    def start_job(self, res, profiles, cfg):
        """Writes to Hermes in a background thread so the server keeps answering; returns {'job': id}. One write at a time. A successful write records `cfg` as the saved weights (see `snapshot_path`)."""
        if any(j['status'] == 'running' for j in self.jobs.values()): raise ApiError(409, 'a write to Hermes is already running')
        job, jid = {'status': 'running', 'done': 0, 'total': 0}, uuid.uuid4().hex
        self.jobs[jid] = job

        def run():
            try:
                result = self.apply_fn(res, profiles, False, lambda done, total: job.update(done=done, total=total))
                atomic_json(self.snapshot, cfg)
                job.update(result=result, status='done')
            except Exception as e: job.update(error=str(e) or type(e).__name__, status='failed')
        threading.Thread(target=run, daemon=True).start()
        return {'job': jid}

    def bundle(self, st):
        """Everything the page displays for a given state (custom weights, aliases, providers, edited entity, highlighted profile)."""
        providers, hp = st.get('providers') or ['nous'], self.clean_profiles(st.get('hermes_profiles'))
        al = st.get('aliases') or {}
        alias_list = al.get('list', [])
        alias_pairs = [(a['id'], a['floor'], a.get('weights')) for a in alias_list]
        eng = self.engine_for(providers, hp)
        aux_ids = list(st.get('aux') if st.get('aux') is not None else DEFAULT_AUX)
        cfg = eng.custom_to_config(st.get('custom') or {}, st.get('delta', 3.5), hp, aux_ids, (alias_list, bool(al.get('free', True))))
        custom, delta, aux_ids, alias_list, has_free = eng.config_to_custom(cfg)
        cfg['providers'] = self.pick(providers)
        eng.set_aliases(alias_list)
        pos = {id(m): i for i, m in enumerate(eng.M)}
        W = lambda k, id: custom.get(f'{k}:{id}') or eng.def_w(k, id)

        def prof(r):
            return {t: (None if not x else {'mi': pos[id(x['m'])], 'q': x['q'], 'co': x['co'], 'moved': x['moved'], 'ind': x['ind'], 'sepfail': x['sepfail']})
                    for t, x in r.items()}

        def aux(r):
            return r and {'mi': pos[id(r['m'])], 'q': r['q'], 'co': r['co'], 'fb': r['fb'], 'tw': [pos[id(t)] for t in r['twins']]}
        data = self.merged(self.pick(providers))
        edit = st.get('edit') or {'k': 'p', 'id': 'default'}
        ek, eid = edit['k'], edit['id']
        if ek == 'p' and eid not in eng.PW or ek == 'a' and eid not in aux_ids: raise ValueError('unknown edited entity: ' + str(eid))
        out = {
            'config': cfg, 'delta': delta, 'order': [a['id'] for a in sorted(alias_list, key=lambda x: x['floor'])],
            'defw': {'p': {i: eng.def_w('p', i) for i in eng.PW}, 'a': {i: eng.def_w('a', i) for i in aux_ids}},
            'profiles': {i: prof(eng.compute_profile(W('p', i), delta)) for i in eng.PW},
            'aux': {i: aux(eng.compute_aux(i, W('a', i))) for i in aux_ids},
            'lam': {'p': {i: eng.lam_of(1 - W('p', i)[ECO]) for i in eng.PW}, 'a': {i: eng.lam_of(1 - W('a', i)[ECO]) for i in aux_ids}},
            'edit': {'default': prof(eng.compute_profile(eng.def_w('p', eid), delta)) if ek == 'p' else aux(eng.compute_aux(eid, eng.def_w('a', eid))),
                     'lam_default': eng.lam_of(1 - eng.def_w(ek, eid)[ECO])},
            'auxspec': {i: eng.AUX.get(i) for i in aux_ids}, 'calibrated': list(PROFILE_SPECS),
        }
        pr = st.get('pr') or 'default'
        out['qpr'] = [eng.qtask(m, W('p', pr)[:NQ]) for m in eng.M]
        key = json.dumps([self.pick(providers), alias_pairs])
        out['models_key'] = key
        if st.get('have') != key:
            keep = ('id', 'name', 'prov', 'tier', 'score', 'pin', 'pout', 'ceff', 'free', 'promo', 'tools', 'vision', 'ctx', 'src')
            out['models'] = [{k: m[k] for k in keep} for m in eng.M]
        out['meta'] = {'n_scored': data['n_scored'], 'n_nous': data['n_nous'], 'log': data['log'], 'fetched_at': data.get('fetched_at')}
        return out


class QuietServer(HTTPServer):
    """HTTPServer that does not print a traceback when the browser drops a connection."""

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError): super().handle_error(request, client_address)


def make_handler(api):
    class Handler(BaseHTTPRequestHandler):
        def allowed(self):
            host = self.headers.get('Host', '')
            origin = self.headers.get('Origin')
            if api.hosts is None:
                return True
            return host in api.hosts and (origin is None or origin.split('://', 1)[-1] in api.hosts)

        def serve(self, method):
            if not self.allowed():
                self.send_error(403, 'host not allowed')
                return
            n = int(self.headers.get('Content-Length') or 0)
            if method == 'POST' and self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                self.send_error(415, 'application/json expected')
                return
            status, ctype, data = api.handle(method, self.path.split('?', 1)[0], self.rfile.read(min(n, MAX_BODY + 1)))
            self.send_response(status)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self): self.serve('GET')
        def do_POST(self): self.serve('POST')
        def log_message(self, *a): pass
    return Handler


def scheduler(api, every=30):
    """Wakes every `every` seconds and lets the API run an autopilot pass when its period elapsed; a failing pass never kills the loop."""
    while True:
        time.sleep(every)
        try: api.tick()
        except Exception: pass


def serve(api, port, host='127.0.0.1', lan=False):
    """Listens on `host` (all interfaces with lan=True), single thread (the engine shares the alias ladder state, the autopilot takes the same lock). LAN mode accepts any Host: it is unauthenticated, the bind is the exposure control."""
    api.hosts = None if lan else {f'127.0.0.1:{port}', f'localhost:{port}'}
    httpd = QuietServer(('0.0.0.0' if lan else host, port), make_handler(api))
    threading.Thread(target=scheduler, args=(api,), daemon=True).start()
    print(f'Hermes Roster: http://127.0.0.1:{port}/  (Ctrl+C to stop)')
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally: httpd.server_close()
