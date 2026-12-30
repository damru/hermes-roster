"""Test helper: answers the page's API requests, one per line (stdin JSON {method, path, body} -> stdout JSON {status, body})."""
import json, sys, tempfile
from pathlib import Path
SRC = Path(__file__).resolve().parent.parent/'src'
sys.path.insert(0, str(SRC))
from hermes_roster.api import Api
import support
support.use_fixture_data()

tmp = Path(tempfile.gettempdir())/'roster-test-weights.json'
api = Api(tmp, support.ops())
for line in sys.stdin:
    req = json.loads(line)
    status, body = api.handle(req['method'], req['path'], req.get('body'))
    print(json.dumps({'status': status, 'body': body}), flush=True)
