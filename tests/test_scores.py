#!/usr/bin/env python3
"""`roster refresh-scores` reads the last generation of the refresh workflow before rewriting the file."""
import io, json, os, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
import hermes_roster.roster as h

tmp = Path(tempfile.mkdtemp())
repo = tmp/'repo'; repo.mkdir()
git = lambda *a: subprocess.run(['git', '-C', str(repo), *a], capture_output=True, text=True, check=True)
git('init', '-q')
assert h.repo_slug(repo) is None, 'un dépôt sans remote ne doit pas avoir de slug'
git('remote', 'add', 'origin', 'git@github.com:damru/hermes-roster.git')
assert h.repo_slug(repo) == 'damru/hermes-roster', h.repo_slug(repo)
git('remote', 'set-url', 'origin', 'https://github.com/damru/hermes-roster')
assert h.repo_slug(repo) == 'damru/hermes-roster', h.repo_slug(repo)

RUN = {'id': 7, 'conclusion': 'success', 'created_at': '2026-12-19T10:26:45Z'}
def zip_of(data):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z: z.writestr('llmstats.json', json.dumps(data))
    return b.getvalue()

def opener(runs=(RUN,), arts=None, payload=None):
    arts = [{'id': 42, 'name': 'llmstats-7', 'expired': False}] if arts is None else arts
    payload = {'models': [{'id': 'a'}, {'id': 'b'}, {'id': 'c'}]} if payload is None else payload
    def get(url):
        if '/actions/workflows/refresh-scores.yml/runs?' in url: return json.dumps({'workflow_runs': list(runs)}).encode()
        if url.endswith('/artifacts'): return json.dumps({'artifacts': arts}).encode()
        if url.endswith('/zip'): return zip_of(payload)
        raise AssertionError(url)
    return get

dest = tmp/'llmstats.json'
dest.write_text('{"models": [{"id": "old"}]}'); os.utime(dest, (0, 0))
msg = h.scores_from_artifact(repo, dest, open_url=opener())
assert msg == 'scores: 3 models from run 7, artifact llmstats-7', msg
assert json.loads(dest.read_text())['models'] == [{'id': 'a'}, {'id': 'b'}, {'id': 'c'}]
assert json.loads((tmp/'llmstats.json.bak').read_text())['models'] == [{'id': 'old'}], 'the previous file must be kept'

msg = h.scores_from_artifact(repo, dest, open_url=opener())
assert msg == 'scores: the local file is newer than the last run, kept', msg

dest.unlink(); (tmp/'llmstats.json.bak').unlink()
msg = h.scores_from_artifact(repo, dest, open_url=opener(runs=[{'id': 6, 'conclusion': 'failure', 'created_at': '2026-12-18T11:25:14Z'}]))
assert msg == 'scores: no successful refresh run, using the local file', msg

msg = h.scores_from_artifact(repo, dest, open_url=opener(arts=[]))
assert msg == 'scores: run 7 has no artifact, using the local file', msg

msg = h.scores_from_artifact(repo, dest, open_url=opener(payload={'models': []}))
assert msg == 'scores: the artifact holds no model, using the local file', msg
assert not dest.exists(), 'a rejected artifact must not write the file'

msg = h.scores_from_artifact(repo, dest, open_url=opener(arts=[{'id': 42, 'name': 'llmstats-7', 'expired': True}]))
assert msg == 'scores: run 7 has no artifact, using the local file', msg

def broken(url): raise OSError('network down')
msg = h.scores_from_artifact(repo, dest, open_url=broken)
assert msg.startswith('scores: artifact unavailable') and not dest.exists(), msg

# the oldest run wins nothing: the scan takes the first successful one, in the order the API returns
seen = []
def watched(url):
    seen.append(url)
    return opener(runs=[{'id': 9, 'conclusion': 'skipped', 'created_at': '2026-12-19T12:00:00Z'}, RUN])(url)
msg = h.scores_from_artifact(repo, dest, open_url=watched)
assert msg == 'scores: 3 models from run 7, artifact llmstats-7', msg
assert any('/runs/7/artifacts' in u for u in seen), seen

print('ok scores-artifact')
