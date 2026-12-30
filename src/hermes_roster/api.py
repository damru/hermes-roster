"""The page's API: the Python engine computes, the page only displays. No transport here: `dashboard/plugin_api.py` carries the calls."""
import json
import subprocess
import threading
import uuid
from pathlib import Path

from . import app, autopilot, store
from .engine import COST_CEIL, COST_FLOOR, DEFAULT_ALIASES, DEFAULT_AUX, ECO, GENERIC_AUX, NQ, PNAME, PRESETS, PROFILE_SPECS, Engine
from .providers import PROVIDERS
from .store import atomic_json, data_path, snapshot_path


def version_info(file=__file__):
    """(label, url) for the footer: the checkout's short commit sha linking the commit, else ('dev', None)."""
    root = Path(file).resolve().parents[2]
    if not (root / '.git').exists(): return 'dev', None
    try: sha = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError): sha = ''
    return (sha[:7], f'https://github.com/damru/hermes-roster/commit/{sha}') if len(sha) >= 7 else ('dev', None)


APP_VERSION, APP_VERSION_URL = version_info()


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Api:
    """API routes; `handle` is pure (no socket), so it can be tested without a server.

    `ops` does the work that leaves this process: `hermes_info()`, `apply(res, profiles, dry_run, progress)`, `remove(doc)`, `refresh(names)`, `refresh_scores()` and `save_scores_key(key)`, i.e. the module `app`.
    A write to Hermes and a refresh run in a background job: their POST returns its id, `GET /api/job/<id>` its progress, so no request outlives the plugin host's time limit.
    """

    def __init__(self, weights_path, ops=app):
        self.weights_path, self.ops = Path(weights_path), ops
        self.jobs = {}
        self.snapshot = snapshot_path(weights_path)
        self.autopilot_path = autopilot.state_path(weights_path)
        self.lock = threading.RLock()

    def handle(self, method, path, doc=None):
        """(status, object) for a request; any validation error becomes a 400. Holds the engine lock: requests run in threads that share the alias ladder."""
        with self.lock:
            return self._handle(method, path, {} if doc is None else doc)

    def _handle(self, method, path, doc):
        try:
            if method == 'GET' and path == '/api/state':
                return 200, self.state()
            if method == 'GET' and path.startswith('/api/job/'):
                if path[9:] not in self.jobs: raise ApiError(404, 'unknown job')
                return 200, dict(self.jobs[path[9:]])
            if method == 'GET' and path == '/api/snapshot':
                cfg = self.applied()
                return 200, {'ok': True, 'cfg': cfg} if cfg else {'ok': False, 'out': 'no saved snapshot yet'}
            if method == 'POST' and path in ('/api/bundle', '/api/config', '/api/save', '/api/apply', '/api/remove', '/api/refresh', '/api/refresh-scores', '/api/autopilot', '/api/scores-key'):
                if not isinstance(doc, dict): raise ApiError(400, 'JSON object expected')
                return 200, {'/api/bundle': self.bundle, '/api/config': self.parse_config, '/api/save': self.save, '/api/apply': self.apply, '/api/remove': self.remove, '/api/refresh': self.refresh, '/api/refresh-scores': self.refresh_scores, '/api/autopilot': self.set_autopilot, '/api/scores-key': self.save_scores_key}[path](doc)
            raise ApiError(404, 'unknown route')
        except ApiError as e:
            return e.status, {'error': str(e)}
        except RuntimeError as e:
            return 502, {'error': str(e)}
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as e:
            return 400, {'error': str(e) or type(e).__name__}

    def saved(self):
        return json.loads(self.weights_path.read_text(encoding='utf-8')) if self.weights_path.is_file() else None

    def applied(self):
        """Weights used by the last write to Hermes, or None."""
        return json.loads(self.snapshot.read_text(encoding='utf-8')) if self.snapshot.is_file() else None

    def remove(self, doc):
        return self.ops.remove(doc)

    def provider_info(self):
        """Per provider: label, source sentence, platform site, catalog URL and whether its data file exists."""
        return {k: {'label': p.label, 'source': p.source, 'platform': p.platform, 'url': p.url, 'ready': data_path(k).is_file()} for k, p in PROVIDERS.items()}

    def refresh(self, doc):
        """Starts the job that downloads and rebuilds the data of the given providers (`providers`: list of names); its result is the new `provider_info`."""
        names = doc.get('providers')
        if not isinstance(names, list) or not names or any(n not in PROVIDERS for n in names): raise ApiError(400, 'providers: list of known provider names expected')
        return self.start_refresh(lambda: self.ops.refresh(names))

    def refresh_scores(self, doc):
        """Starts the job that rewrites the LLM Stats scores from their API and rebuilds the data; its result is the new `provider_info`."""
        return self.start_refresh(self.ops.refresh_scores)

    def start_refresh(self, work):
        def run(job):
            work()
            return {'provider_info': self.provider_info()}
        return self.start_job('refresh', 'a refresh is already running', run)

    def save_scores_key(self, doc):
        """Stores the LLM Stats key the page submits (`key`). The value is never echoed back."""
        self.ops.save_scores_key(doc.get('key'))
        return {'ok': True, 'scores_key': bool(store.env('LLMSTATS_API_KEY'))}

    def state(self):
        """What the page needs before any computation: providers, Hermes detection, saved weights, defaults, the cost constants of the economy formula and the autopilot settings."""
        return {'providers': list(PROVIDERS), 'hermes': self.ops.hermes_info(), 'saved': self.saved(), 'applied': self.applied(), 'weights_file': self.weights_path.name, 'version': APP_VERSION, 'version_url': APP_VERSION_URL, 'presets': PRESETS, 'refreshing': self.running('refresh'), 'scores_key': bool(store.env('LLMSTATS_API_KEY')),
                'constants': {'cost_floor': COST_FLOOR, 'cost_ceil': COST_CEIL},
                'provider_info': self.provider_info(),
                'autopilot': autopilot.read(self.autopilot_path),
                'defaults': {'generic_aux': GENERIC_AUX, 'aux': DEFAULT_AUX, 'aliases': [{'id': a, 'floor': f} for a, f in DEFAULT_ALIASES]}}

    def set_autopilot(self, doc):
        """Saves the autopilot settings the page submits (see `autopilot.configure`); the gateway that hosts the plugin runs the passes."""
        doc = {k: doc[k] for k in ('enabled', 'minutes', 'profiles') if doc.get(k) is not None}
        return {'ok': True, 'autopilot': autopilot.configure(self.autopilot_path, doc, [p['name'] for p in self.ops.hermes_info()['profiles']])}

    @staticmethod
    def clean_profiles(hp):
        if hp is None: return []
        if not isinstance(hp, list): raise ValueError('hermes_profiles: list expected')
        if not all(isinstance(p, dict) and isinstance(p.get('name'), str) and PNAME.match(p['name']) for p in hp): raise ValueError('hermes_profiles: invalid name')
        return [{'name': p['name'], 'description': str(p.get('description') or '')[:300]} for p in hp]

    def pick_free(self, providers, free_only):
        """`free_only` (see the weights config): the given names kept among the active providers — those providers' paid models stay out of the analysis. Unknown names are refused."""
        if not free_only: return []
        ks = store.pick_providers(free_only)
        return [k for k in ks if k in providers]

    def engine_for(self, providers, hp, free_only=()):
        names = store.pick_providers(providers or ['nous'])
        eng = Engine(store.merged_data(names), free_only=self.pick_free(names, free_only))
        eng.add_profiles([p['name'] for p in hp])
        return eng

    def parse_config(self, doc):
        cfg = doc.get('config')
        providers = doc.get('providers') or (cfg or {}).get('providers') or (cfg or {}).get('provider') or ['nous']
        free_only = self.pick_free(store.pick_providers(providers), doc.get('free_only') or (cfg or {}).get('free_only') or [])
        hp = self.clean_profiles((cfg or {}).get('hermes_profiles'))
        eng = self.engine_for(providers, hp, free_only)
        custom, delta, aux_list, alias_list, has_free, staff = eng.config_to_custom(cfg)
        return {'custom': custom, 'delta': delta, 'hermes_profiles': hp, 'aux': aux_list, 'providers': store.pick_providers(providers), 'free_only': free_only,
                'aliases': {'list': alias_list, 'free': has_free}, 'staff': staff}

    def save(self, doc):
        cfg = doc.get('config')
        self.parse_config({'config': cfg})
        atomic_json(self.weights_path, cfg)
        return {'ok': True, 'path': str(self.weights_path)}

    def apply(self, doc):
        """Previews (default) or writes the selection of `config` to the given Hermes profiles (all detected ones when none are given). Only an explicit `dry_run: false` writes."""
        cfg = doc.get('config')
        providers = store.pick_providers(doc.get('providers') or (cfg or {}).get('providers') or ['nous'])
        free_only = self.pick_free(providers, doc.get('free_only') or (cfg or {}).get('free_only') or [])
        hp = self.clean_profiles((cfg or {}).get('hermes_profiles'))
        profiles = doc.get('profiles') or [p['name'] for p in self.ops.hermes_info()['profiles']] or ['default']
        if not (isinstance(profiles, list) and all(isinstance(p, str) and PNAME.match(p) for p in profiles)): raise ValueError('profiles: invalid name')
        res = self.engine_for(providers, hp, free_only).run_selection({**cfg, 'providers': providers, 'free_only': free_only})
        if doc.get('dry_run') is not False: return self.ops.apply(res, profiles, True)
        return self.start_job('write', 'a write to Hermes is already running', lambda job: self.write(res, profiles, cfg, job))

    def write(self, res, profiles, cfg, job):
        """Writes a selection to Hermes, then records `cfg` as the saved weights (see `snapshot_path`)."""
        result = self.ops.apply(res, profiles, False, lambda done, total: job.update(done=done, total=total))
        atomic_json(self.snapshot, cfg)
        return result

    def running(self, kind):
        return any(j['kind'] == kind and j['status'] == 'running' for j in self.jobs.values())

    def start_job(self, kind, busy, work):
        """Runs `work(job)` in a background thread; returns {'job': id}. One job of each kind at a time: a second one is refused with 409 and the message `busy`."""
        if self.running(kind): raise ApiError(409, busy)
        job, jid = {'kind': kind, 'status': 'running', 'done': 0, 'total': 0}, uuid.uuid4().hex
        self.jobs[jid] = job

        def run():
            try: job.update(result=work(job), status='done')
            except Exception as e: job.update(error=str(e) or type(e).__name__, status='failed')
        threading.Thread(target=run, daemon=True).start()
        return {'job': jid}

    @staticmethod
    def data_stamp(providers):
        """Identity of the files the models come from: a rebuild or a scores refresh must reach the page even when the alias configuration is unchanged."""
        out = []
        for p in [*(data_path(k) for k in providers), store.data_dir()/'llmstats.json']:
            try:
                s = p.stat(); out.append([p.name, s.st_mtime_ns, s.st_size])
            except OSError:
                out.append([p.name, None, None])
        return out

    def bundle(self, st):
        """Everything the page displays for a given state (custom weights, aliases, staff keys, providers, edited entity, highlighted profile)."""
        providers, hp = st.get('providers') or ['nous'], self.clean_profiles(st.get('hermes_profiles'))
        free_only = self.pick_free(store.pick_providers(providers), st.get('free_only') or [])
        al = st.get('aliases') or {}
        alias_list = al.get('list', [])
        alias_pairs = [(a['id'], a['floor'], a.get('weights')) for a in alias_list]
        eng = self.engine_for(providers, hp, free_only)
        aux_ids = list(st.get('aux') if st.get('aux') is not None else DEFAULT_AUX)
        staff = st.get('staff') or []
        if not isinstance(staff, list) or any(not isinstance(k, str) for k in staff): raise ValueError('staff: list of keys expected')
        cfg = eng.custom_to_config(st.get('custom') or {}, st.get('delta', 3.5), hp, aux_ids, (alias_list, bool(al.get('free', True))), staff)
        custom, delta, aux_ids, alias_list, has_free, staff = eng.config_to_custom(cfg)
        cfg['providers'] = store.pick_providers(providers)
        cfg['free_only'] = free_only
        eng.set_aliases(alias_list)
        pos = {id(m): i for i, m in enumerate(eng.M)}
        W = lambda k, id: custom.get(f'{k}:{id}') or eng.def_w(k, id)

        def prof(r):
            return {t: (None if not x else {'mi': pos[id(x['m'])], 'q': x['q'], 'co': x['co'], 'moved': x['moved'], 'ind': x['ind'], 'sepfail': x['sepfail']})
                    for t, x in r.items()}

        def aux(r):
            return r and {'mi': pos[id(r['m'])], 'q': r['q'], 'co': r['co'], 'fb': r['fb'], 'tw': [pos[id(t)] for t in r['twins']]}
        data = store.merged_data(store.pick_providers(providers))
        edit = st.get('edit') or {'k': 'p', 'id': 'default'}
        ek, eid = edit['k'], edit['id']
        if ek == 'p' and eid not in eng.PW or ek == 'a' and eid not in aux_ids or ek == 'e' and eid not in staff: raise ValueError('unknown edited entity: ' + str(eid))
        out = {
            'config': cfg, 'delta': delta, 'order': [a['id'] for a in sorted(alias_list, key=lambda x: x['floor'])],
            'defw': {'p': {i: eng.def_w('p', i) for i in eng.PW}, 'a': {i: eng.def_w('a', i) for i in aux_ids}, 'e': {i: eng.def_w('e', i) for i in staff}},
            'profiles': {i: prof(eng.compute_profile(W('p', i), delta)) for i in eng.PW},
            'aux': {i: aux(eng.compute_aux(i, W('a', i))) for i in aux_ids},
            'staff': {i: aux(eng.compute_aux(i, W('e', i), GENERIC_AUX)) for i in staff},
            'lam': {'p': {i: eng.lam_of(1 - W('p', i)[ECO]) for i in eng.PW}, 'a': {i: eng.lam_of(1 - W('a', i)[ECO]) for i in aux_ids}, 'e': {i: eng.lam_of(1 - W('e', i)[ECO]) for i in staff}},
            'edit': {'default': prof(eng.compute_profile(eng.def_w('p', eid), delta)) if ek == 'p' else aux(eng.compute_aux(eid, eng.def_w(ek, eid), GENERIC_AUX if ek == 'e' else None)),
                     'lam_default': eng.lam_of(1 - eng.def_w(ek, eid)[ECO])},
            'auxspec': {i: eng.AUX.get(i) for i in aux_ids}, 'calibrated': list(PROFILE_SPECS),
        }
        pr = st.get('pr') or 'default'
        out['qpr'] = [eng.qtask(m, W('p', pr)[:NQ]) for m in eng.M]
        key = json.dumps([store.pick_providers(providers), free_only, alias_pairs, self.data_stamp(store.pick_providers(providers))])
        out['models_key'] = key
        if st.get('have') != key:
            keep = ('id', 'name', 'prov', 'tier', 'score', 'pin', 'pout', 'ceff', 'free', 'promo', 'tools', 'vision', 'ctx', 'src')
            out['models'] = [{k: m[k] for k in keep} for m in eng.M]
        out['unscored'] = data.get('unrated') or []
        out['meta'] = {'n_scored': data['n_scored'], 'n_nous': data['n_nous'], 'log': data['log'], 'fetched_at': data.get('fetched_at')}
        return out
