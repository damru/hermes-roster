"""Aide de test : exécute une requête de l'API sans socket (stdin JSON {method, path, body} -> stdout JSON {status, body})."""
import json, sys, tempfile
from pathlib import Path
SRC = Path(__file__).resolve().parent.parent/'src'
sys.path.insert(0, str(SRC))
import roster, server

req = json.load(sys.stdin)
tmp = Path(tempfile.gettempdir())/'roster-test-weights.json'
api = server.Api(roster.merged_data, lambda: {'detected': False, 'profiles': [], 'aux': []}, roster.pick_providers, tmp, SRC/'roster.html')
status, ctype, data = api.handle(req['method'], req['path'], json.dumps(req['body']).encode() if req.get('body') is not None else b'')
print(json.dumps({'status': status, 'body': data.decode('utf-8') if ctype == 'application/json' else '<html>'}))
