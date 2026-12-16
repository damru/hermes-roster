"""Local HTTP API for roster: the Python engine computes, the page only displays (`roster serve`)."""
import json
import os
import sys
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from engine import DEFAULT_ALIASES, DEFAULT_AUX, ECO, GENERIC_AUX, NQ, PNAME, Engine

MAX_BODY = 1 << 20


def atomic_json(path, obj):
    """Writes `obj` as JSON to `path` through a temporary file in the same folder, so a reader never sees a half-written file."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def snapshot_path(weights_path):
    """File holding the weights used by the last write to Hermes, next to the weights file (roster-weights.json -> roster-weights.saved.json)."""
    p = Path(weights_path)
    return p.with_name(p.stem + '.saved.json')


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Api:
    """API routes; `handle` is pure (no socket), so it can be tested without a server.

    `merged(providers)` returns the providers' merged data, `hermes_info()` the detected profiles and slots,
    `pick(v)` validates a list of providers, `apply(res, profiles, dry_run, progress)` previews or writes a selection to Hermes. A write runs in a background job (`POST /api/apply` returns its id, `GET /api/job/<id>` its progress): it takes about a second per setting.
    """

    def __init__(self, merged, hermes_info, pick, weights_path, page_path, apply=None):
        self.merged, self.hermes_info, self.pick, self.apply_fn = merged, hermes_info, pick, apply
        self.weights_path, self.page_path = Path(weights_path), Path(page_path)
        self.jobs = {}
        self.snapshot = snapshot_path(weights_path)

    def handle(self, method, path, body=b''):
        """(status, content-type, bytes) for a request; any validation error becomes a JSON 400."""
        try:
            if method == 'GET' and path == '/':
                return 200, 'text/html; charset=utf-8', self.page_path.read_bytes()
            if method == 'GET' and path == '/api/state':
                return self.reply(self.state())
            if method == 'GET' and path.startswith('/api/job/'):
                if path[9:] not in self.jobs: raise ApiError(404, 'unknown job')
                return self.reply(self.jobs[path[9:]])
            if method == 'GET' and path == '/api/snapshot':
                if self.snapshot.is_file(): return self.reply({'ok': True, 'cfg': json.loads(self.snapshot.read_text())})
                return self.reply({'ok': False, 'out': 'no saved snapshot yet'})
            if method == 'POST' and path in ('/api/bundle', '/api/config', '/api/save', '/api/apply', '/api/remove'):
                if len(body) > MAX_BODY: raise ApiError(413, 'request body too large')
                doc = json.loads(body or b'{}')
                if not isinstance(doc, dict): raise ApiError(400, 'JSON object expected')
                return self.reply({'/api/bundle': self.bundle, '/api/config': self.parse_config, '/api/save': self.save, '/api/apply': self.apply, '/api/remove': remove_remove}[path](doc))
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

    def state(self):
        hermes = self.hermes_info()
        return {'providers': self.pick('all'), 'hermes': hermes, 'saved': self.saved(), 'applied': json.loads(self.snapshot.read_text(encoding='utf-8')) if self.snapshot.is_file() else None, 'weights_file': self.weights_path.name,
                'defaults': {'generic_aux': GENERIC_AUX, 'aux': DEFAULT_AUX, 'aliases': [{'id': a, 'floor': f} for a, f in DEFAULT_ALIASES]}}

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
                'aliases': {'list': [{'id': a, 'floor': f} for a, f in alias_list], 'free': has_free}}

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
        alias_pairs = [(a['id'], a['floor']) for a in al.get('list', [])]
        eng = self.engine_for(providers, hp)
        aux_ids = list(st.get('aux') if st.get('aux') is not None else DEFAULT_AUX)
        cfg = eng.custom_to_config(st.get('custom') or {}, st.get('delta', 3.5), hp, aux_ids, (alias_pairs, bool(al.get('free', True))))
        custom, delta, aux_ids, alias_list, has_free = eng.config_to_custom(cfg)
        cfg['providers'] = self.pick(providers)
        eng.set_aliases(alias_list)
        pos = {id(m): i for i, m in enumerate(eng.M)}
        W = lambda k, id: custom.get(f'{k}:{id}') or eng.def_w(k, id)

        def prof(r):
            return {t: (None if not x else {'mi': pos[id(x['m'])], 'q': x['q'], 'co': x['co'], 'moved': x['moved'], 'ind': x['ind'], 'sepfail': x['sepfail']})
                    for t, x in r.items()}

        def aux(r):
            return r and {'mi': pos[id(r['m'])], 'q': r['q'], 'co': r['co'], 'fb': r['fb']}
        data = self.merged(self.pick(providers))
        edit = st.get('edit') or {'k': 'p', 'id': 'default'}
        ek, eid = edit['k'], edit['id']
        if ek == 'p' and eid not in eng.PW or ek == 'a' and eid not in aux_ids: raise ValueError('unknown edited entity: ' + str(eid))
        out = {
            'config': cfg, 'delta': delta, 'order': [a for a, _ in sorted(alias_list, key=lambda x: x[1])],
            'defw': {'p': {i: eng.def_w('p', i) for i in eng.PW}, 'a': {i: eng.def_w('a', i) for i in aux_ids}},
            'profiles': {i: prof(eng.compute_profile(W('p', i), delta)) for i in eng.PW},
            'aux': {i: aux(eng.compute_aux(i, W('a', i))) for i in aux_ids},
            'lam': {'p': {i: eng.lam_of(1 - W('p', i)[ECO]) for i in eng.PW}, 'a': {i: eng.lam_of(1 - W('a', i)[ECO]) for i in aux_ids}},
            'edit': {'default': prof(eng.compute_profile(eng.def_w('p', eid), delta)) if ek == 'p' else aux(eng.compute_aux(eid, eng.def_w('a', eid))),
                     'lam_default': eng.lam_of(1 - eng.def_w(ek, eid)[ECO])},
            'auxspec': {i: eng.AUX.get(i) for i in aux_ids}, 'calibrated': list(data['prof']),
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


def serve(api, port, host='127.0.0.1', lan=False):
    """Listens on `host` (all interfaces with lan=True), single thread (the engine shares the alias ladder state). LAN mode accepts any Host: it is unauthenticated, the bind is the exposure control."""
    api.hosts = None if lan else {f'127.0.0.1:{port}', f'localhost:{port}'}
    httpd = QuietServer(('0.0.0.0' if lan else host, port), make_handler(api))
    print(f'Hermes Roster: http://127.0.0.1:{port}/  (Ctrl+C to stop)')
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally: httpd.server_close()


def remove_remove(doc):
    import subprocess, sys
    from pathlib import Path
    cmd = [sys.executable, str(Path(__file__).resolve().parent / 'roster.py'), 'remove', doc.get('type', 'alias'), str(doc.get('name', ''))]
    for p in (doc.get('profiles') or []): cmd += ['--profile', str(p)]
    if doc.get('all'): cmd.append('--all')
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent))
    return {'ok': r.returncode == 0, 'out': (r.stdout or '') + (r.stderr or '')}


def snapshot_get(doc):
    import json
    from pathlib import Path
    import server as S
    w = Path(__file__).resolve().parent / 'data' / 'roster-weights.json'
    p = S.snapshot_path(w)
    if not p.is_file(): return {'ok': False, 'out': 'no saved snapshot yet'}
    return {'ok': True, 'cfg': json.loads(p.read_text())}
