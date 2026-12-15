"""Test de la CLI sans toucher à Hermes : exécution simulée (run factice) + dry-run."""
import io, json, sys, tempfile, contextlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
import roster as h

tmp = Path(tempfile.mkdtemp()); cfgp = tmp/'config.yaml'; cfgp.write_text('model: {default: x}\n')
calls = []
class R:  # sous-process factice
    def __init__(s, out='', code=0): s.stdout, s.stderr, s.returncode = out, '', code
def fake(cmd, **kw):
    calls.append(cmd)
    return R(str(cfgp)) if cmd[-1] == 'path' else R()
def run(argv, runner=fake, exe='X.exe'):
    old = h.find_hermes; h.find_hermes = lambda e=None: exe
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sys.argv = ['roster.py'] + argv
            code = patched_main(runner)
        return code, buf.getvalue()
    finally: h.find_hermes = old
def patched_main(runner):
    orig = h.cmd_update
    h.cmd_update = lambda a, run=runner: orig(a, run)
    try: return h.main()
    finally: h.cmd_update = orig
live = str(tmp/'live.json')
home = tmp/'home'; (home/'profiles'/'ada').mkdir(parents=True); (home/'profiles'/'nouveau').mkdir(); (home/'profiles'/'Bad Name').mkdir()
(home/'config.yaml').write_text('x: 1\n'); (home/'SOUL.md').write_text('# Titre\n\nAgent par défaut.\n\nSuite.')
(home/'profiles'/'ada'/'profile.yaml').write_text('description: "Dev et infra"\n'); (home/'profiles'/'nouveau'/'SOUL.md').write_text('Je suis un nouveau profil.')
H = ['--hermes-home', str(home)]
found = h.discover_profiles(h.hermes_root(str(home)))
assert [p['name'] for p in found] == ['default', 'ada', 'nouveau'], found
assert [p['description'] for p in found] == ['Agent par défaut.', 'Dev et infra', 'Je suis un nouveau profil.'], found
code, out = run(['profiles', '--out', str(tmp/'p.json')] + H); assert code == 0 and json.loads((tmp/'p.json').read_text(encoding='utf-8'))['hermes_profiles'][1]['name'] == 'ada', out
# 1. défaut : live seulement, aucun appel hermes
calls.clear(); code, out = run(['update', '--live-file', live] + H); assert code == 0 and not calls and Path(live).exists(), (code, out, calls)
d = json.loads(Path(live).read_text(encoding='utf-8')); assert d['selection']['profiles']['ada']['free']['name'] and d['selection']['auxiliary']['mcp']
# 2. --apply --dry-run : plan, pas de set
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--profile', 'ada']); assert code == 0 and not calls and 'model_aliases.deep.model' in out and 'web_extract' not in out, out
# 3. --apply : path (sauvegarde) puis set
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--profile', 'ada']); assert code == 0, out
sets = [c for c in calls if c[-4:-3] == ['set'] or 'set' in c]; assert calls[0][-1] == 'path' and '-p' in calls[0] and len(sets) == 2*5+3*18, (len(sets), calls[:3])
assert list(tmp.glob('config.yaml.roster.bak-*')), 'sauvegarde absente'
# 3b. --all : 7 profils
calls.clear(); code, out = run(['update', '--live-file', live, '--apply', '--dry-run', '--all'] + H); assert code == 0 and 'profils : default, ada, nouveau' in out and 'model_aliases.deep.model' in out, out
# 4. hermes absent : code 3, rien écrit
calls.clear(); code, out = run(['update', '--live-file', live, '--apply'], exe=None); assert code == 3 and not calls
# 5. échec d'un set : code 5
def failing(cmd, **kw): return R(str(cfgp)) if cmd[-1] == 'path' else R('', 1)
code, out = run(['update', '--live-file', live, '--apply'], runner=failing); assert code == 5, out
print('ok')

import argparse, roster as H
ns = argparse.Namespace(weights=None, data=None, delta=None, provider=['openrouter'])
_, r = H.load(ns)
assert all(v == 'openrouter' for _, k, v in H.plan(r, ['default']) if k.endswith('.provider'))
_, r2 = H.load(argparse.Namespace(weights=None, data=None, delta=None, provider=['all']))
prov2 = {v for _, k, v in H.plan(r2, ['default']) if k.endswith('.provider')}
assert prov2 <= {'nous', 'openrouter'} and r2['profiles']['default']['small']['src'] in prov2
assert H.main(['refresh', '--provider', 'openrouter', '--catalog-file', str(ROOT/'data'/'openrouter.json'), '--out', str(ROOT/'data'/'_t.json')]) == 0
(ROOT/'data'/'_t.json').unlink(); print('ok provider')
