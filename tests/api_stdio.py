"""Test helper: runs API requests without a socket, one per line (stdin JSON {method, path, body} -> stdout JSON {status, body})."""
import json, sys, tempfile
from pathlib import Path
SRC = Path(__file__).resolve().parent.parent/'src'
sys.path.insert(0, str(SRC))
from hermes_roster import server, store
import support
support.use_fixture_data()

tmp = Path(tempfile.gettempdir())/'roster-test-weights.json'
api = server.Api(store.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, store.pick_providers, tmp, SRC/'hermes_roster'/'roster.html')
for line in sys.stdin:
    req = json.loads(line)
    status, ctype, data = api.handle(req['method'], req['path'], json.dumps(req['body']).encode() if req.get('body') is not None else b'')
    print(json.dumps({'status': status, 'body': data.decode('utf-8') if ctype == 'application/json' else '<html>'}), flush=True)
