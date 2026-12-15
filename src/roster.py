#!/usr/bin/env python3
"""roster : titulaires par profil/tier et par slot auxiliaire, depuis data.json + un fichier de poids.

Deux niveaux de sauvegarde :
  live        (défaut) `update` écrit live.json (poids + sélection). Temporaire, ne touche pas à Hermes.
  définitif   `update --apply` écrit aussi dans Hermes via `hermes config set`, seulement si la CLI hermes
              est détectée : auxiliary.<slot>.{provider,model} et model_aliases.<tier>.{provider,model}.

  select    calcule et imprime (json | hermes), n'écrit rien.
  refresh   régénère data-<provider>.json (catalogue Nous ou OpenRouter + scores LLM-Stats)
  profiles  liste les profils Hermes détectés + leur description (profile.yaml, sinon SOUL.md).
            Un profil absent de data.json reçoit les poids du profil default.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
DATA = Path(__file__).resolve().parent.parent/'data'
from engine import Engine
import catalog

SKIP_SLOTS = {'web_extract'}                 # plus de LLM auxiliaire dans Hermes (hermes_cli/config_defaults.py)


def find_hermes(explicit=None):
    cands = [explicit, os.environ.get('HERMES_BIN'), shutil.which('hermes')]
    homes = [os.environ.get('HERMES_HOME'), os.environ.get('LOCALAPPDATA') and Path(os.environ['LOCALAPPDATA'])/'hermes', Path.home()/'.hermes']
    for h in filter(None, homes):
        for n in ('hermes.exe', 'hermes'): cands.append(Path(h)/'bin'/n)
    for c in filter(None, cands):
        if Path(c).is_file(): return str(c)
    return None


def hermes_root(explicit=None):
    """Racine Hermes : --hermes-home, HERMES_HOME, %LOCALAPPDATA%/hermes, ~/.hermes (celle qui a un config.yaml d'abord)."""
    homes = [Path(h) for h in (explicit, os.environ.get('HERMES_HOME'),
             os.environ.get('LOCALAPPDATA') and Path(os.environ['LOCALAPPDATA'])/'hermes', Path.home()/'.hermes') if h]
    return next((h for h in homes if (h/'config.yaml').is_file()), next((h for h in homes if h.is_dir()), None))


def describe(d):
    """Description d'un profil : `description:` de profile.yaml, sinon premier paragraphe de SOUL.md (200 car. max)."""
    y = d/'profile.yaml'
    if y.is_file():
        m = re.search(r'^description:[ \t]*(.*(?:\n[ \t]+\S.*)*)', y.read_text(encoding='utf-8', errors='replace'), re.M)   # + lignes de continuation
        txt = re.sub(r'^[>|][+-]?\s*', '', ' '.join(m.group(1).split())).strip('"\'') if m else ''
        if txt: return txt[:200]
    soul = d/'SOUL.md'
    if soul.is_file():
        for para in re.split(r'\n\s*\n', soul.read_text(encoding='utf-8', errors='replace')):
            para = ' '.join(l for l in para.splitlines() if not l.lstrip().startswith('#')).strip()
            if para: return para[:200]
    return ''


def discover_profiles(root):
    if not root: return []
    out = [{'name': 'default', 'description': describe(root)}] if root.is_dir() else []
    pdir = root/'profiles'
    for d in sorted(pdir.iterdir()) if pdir.is_dir() else []:
        if d.is_dir() and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', d.name): out.append({'name': d.name, 'description': describe(d)})
    return out


def discover_aux(root):
    """Clés `auxiliary.<slot>` du config.yaml du profil default (ordre du fichier). Lecture seule."""
    f = root and Path(root)/'config.yaml'
    if not (f and f.is_file()): return []
    out, inside = [], False
    for line in f.read_text(encoding='utf-8', errors='replace').splitlines():
        if re.match(r'^\S', line) and not line.startswith('#'): inside = line.startswith('auxiliary:')
        m = inside and re.match(r'^  ([a-z][a-z0-9_]{0,63}):', line)
        if m and m.group(1) not in out: out.append(m.group(1))
    return out


def pick_providers(v):
    """'nous', ['nous', 'openrouter'] ou 'all' -> liste de providers connus, sans doublon, dans l'ordre du catalogue."""
    v = [v] if isinstance(v, str) else list(v)
    if 'all' in v: return list(catalog.PROVIDERS)
    bad = [k for k in v if k not in catalog.PROVIDERS]
    if bad or not v: raise ValueError('provider inconnu : ' + ', '.join(bad or ['(liste vide)']))
    return [k for k in catalog.PROVIDERS if k in v]


def hermes_provider(r):
    return catalog.PROVIDERS[r['src']]['hermes']


def data_path(provider, explicit=None):
    return Path(explicit) if explicit else DATA/('data.json' if provider == 'nous' else f'data-{provider}.json')


def merged_data(providers, explicit=None):
    """Données fusionnées des providers donnés (chaque modèle porte son provider dans `src`)."""
    return catalog.merge([(k, json.loads(data_path(k, explicit).read_text(encoding='utf-8'))) for k in providers])


def load(a, extra=(), aux=()):
    cfg = json.loads(Path(a.weights).read_text(encoding='utf-8')) if a.weights else {'version': 1}
    providers = pick_providers(a.provider or cfg.get('providers') or cfg.get('provider') or ['nous'])
    data = merged_data(providers, a.data if len(providers) == 1 else None)
    if a.delta is not None: cfg['delta'] = a.delta
    eng = Engine(data)
    eng.add_profiles(extra)
    if aux and cfg.get('aux') is None:
        cfg['aux'] = {k: {'weights': eng.def_w('a', k)[:8], 'sat': eng.def_w('a', k)[8]} for k in aux}
    cfg.pop('provider', None)
    cfg['providers'] = providers
    return cfg, eng.run_selection(cfg)


def fragment(res):
    out = [f"# généré par roster.py, écart minimal {res['delta']:g}", 'auxiliary:']
    for slot, r in res['auxiliary'].items():
        if slot not in SKIP_SLOTS and r:
            out += [f'  {slot}:', f'    provider: {hermes_provider(r)}', f"    model: {r['id']}"]
            if r.get('fallback_id'): out += ['    fallback_chain:', f"      - provider: {catalog.PROVIDERS[r['fallback_src']]['hermes']}", f"        model: {r['fallback_id']}"]
    for p, t in res['profiles'].items():
        out += ['', f'# profil {p}', 'model_aliases:']
        for tier in res['aliases']:
            if t.get(tier): out += [f'  {tier}:', f'    model: {t[tier]["id"]}', f'    provider: {hermes_provider(t[tier])}']
    return '\n'.join(out)


def chain(r):
    """Valeur JSON de fallback_chain (liste lue en YAML par `hermes config set`)."""
    return json.dumps([{'provider': catalog.PROVIDERS[r['fallback_src']]['hermes'], 'model': r['fallback_id']}])


def plan(res, profiles):
    """[(profil, clé, valeur)] : model_aliases du profil (res['aliases'], dans l'ordre de la config) + slots auxiliaires. Les alias retirés de la config ne sont pas supprimés de Hermes."""
    out = []
    for p in profiles:
        if p not in res['profiles']: raise ValueError(f'profil inconnu : {p}')
        for tier in res['aliases']:
            r = res['profiles'][p].get(tier)
            if r: out += [(p, f'model_aliases.{tier}.model', r['id']), (p, f'model_aliases.{tier}.provider', hermes_provider(r))]
        for slot, r in res['auxiliary'].items():
            if r and slot not in SKIP_SLOTS:
                out += [(p, f'auxiliary.{slot}.model', r['id']), (p, f'auxiliary.{slot}.provider', hermes_provider(r))]
                if r.get('fallback_id'): out.append((p, f'auxiliary.{slot}.fallback_chain', chain(r)))
    return out


def config_file(root, profile):
    return (root if profile == 'default' else root/'profiles'/profile)/'config.yaml'


def current_values(path, keys):
    """Valeurs actuelles (clés pointées, 3 niveaux max) lues dans un config.yaml, sans dépendance YAML. Lecture seule."""
    if not path.is_file(): return {}
    stack, out = [], {}
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        m = re.match(r'^(\s*)([A-Za-z0-9_.-]+):[ \t]*(.*?)\s*$', line)
        if not m or m.group(3).startswith('#'): continue
        ind = len(m.group(1)); stack = [(i, k) for i, k in stack if i < ind]
        v = m.group(3).split(' #')[0].strip().strip('"\'')
        key = '.'.join([k for _, k in stack] + [m.group(2)])
        if v == '': stack.append((ind, m.group(2)))
        elif key in keys: out[key] = v
    return out


def hcmd(exe, profile, *args):
    return [exe] + (['-p', profile] if profile != 'default' else []) + ['config', *args]


def apply_to_hermes(exe, steps, profiles, run=subprocess.run, env=None):
    """Sauvegarde chaque config.yaml puis exécute les `hermes config set`. Retourne un code de sortie."""
    for p in profiles:
        r = run(hcmd(exe, p, 'path'), capture_output=True, text=True, env=env)
        lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
        path = Path(lines[-1]) if lines else None
        if not (path and path.is_file()):
            print(f'config introuvable pour {p} : abandon, rien écrit.', file=sys.stderr); return 4
        bak = path.with_name(f'{path.name}.roster.bak-{time.strftime("%Y%m%dT%H%M%S")}')
        shutil.copy2(path, bak); print(f'sauvegarde : {bak}')
    for p, key, val in steps:
        r = run(hcmd(exe, p, 'set', key, val), capture_output=True, text=True, env=env)
        if r.returncode:
            print(f'échec [{p}] {key} : {(r.stderr or r.stdout).strip()[-300:]}', file=sys.stderr); return 5
    return 0


def cmd_select(a):
    _, res = load(a)
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == 'json' else fragment(res))
    return 0


def cmd_serve(a):
    """Sert la page et l'API de calcul sur 127.0.0.1 ; les poids sont lus et enregistrés dans le fichier --weights."""
    import server
    here = Path(__file__).parent
    root = hermes_root(a.hermes_home)
    info = lambda: {'detected': bool(find_hermes()), 'profiles': discover_profiles(root), 'aux': discover_aux(root)}
    api = server.Api(merged_data, info, pick_providers, a.weights or DATA/'roster-weights.json', here/'roster.html')
    server.serve(api, a.port)
    return 0


def cmd_refresh(a):
    """Régénère data-<provider>.json : catalogue du provider (API) + scores LLM-Stats."""
    p = catalog.PROVIDERS[a.provider]
    if a.catalog_file: cat = json.loads(Path(a.catalog_file).read_text(encoding='utf-8'))
    else:
        key = os.environ.get(p['key_env'])
        print(f"GET {p['url']} " + ('avec clé' if key else f"sans clé ({p['key_env']} absente)"))
        cat = catalog.fetch(a.provider, key)
    base = json.loads(data_path('nous').read_text(encoding='utf-8'))
    d = catalog.build(a.provider, cat, Path(a.scores).read_text(encoding='utf-8'), base['prof'], base['auxspec'])
    out = data_path(a.provider, a.out)
    out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{out} : {d['n_scored']} modèles scorés sur {d['n_nous']} entrées ({', '.join(f'{k} {v}' for k, v in d['log'].items())})")
    return 0


def cmd_profiles(a):
    found = discover_profiles(hermes_root(a.hermes_home))
    if not found: print('aucun profil Hermes détecté (--hermes-home ?)', file=sys.stderr); return 3
    txt = json.dumps({'version': 1, 'hermes_profiles': found, 'hermes_aux': discover_aux(hermes_root(a.hermes_home))}, indent=2, ensure_ascii=False)
    if a.out: Path(a.out).write_text(txt, encoding='utf-8'); print(f'{len(found)} profil(s) -> {a.out}')
    else: print(txt)
    return 0


def cmd_update(a, run=subprocess.run):
    found = discover_profiles(hermes_root(a.hermes_home))
    if a.all and not found: print('--all : aucun profil Hermes détecté (--hermes-home ?)', file=sys.stderr); return 3
    if a.all: a.profile = [p['name'] for p in found]
    cfg, res = load(a, [p['name'] for p in found] + a.profile, discover_aux(hermes_root(a.hermes_home)))
    if found: cfg['hermes_profiles'] = found
    live = Path(a.live_file)
    live.write_text(json.dumps({'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'config': cfg, 'selection': res}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'live : {live} ({len(res["customized"])} entité(s) personnalisée(s), écart {res["delta"]:g})')
    if not a.apply: return 0
    exe = find_hermes(a.hermes)
    if not exe:
        print("CLI hermes introuvable (PATH, --hermes, HERMES_BIN, HERMES_HOME/bin) : rien n'est écrit dans Hermes.", file=sys.stderr); return 3
    steps = plan(res, a.profile)
    print(f'hermes : {exe}\nprofils : {", ".join(a.profile)} · {len(steps)} réglages' + (' · dry-run' if a.dry_run else ''))
    root = hermes_root(a.hermes_home)
    cur = {p: current_values(config_file(root, p), {k for q, k, _ in steps if q == p}) for p in a.profile} if root else {}
    changed = 0
    for p, key, val in steps:
        old = cur.get(p, {}).get(key)
        changed += old != val
        print(f'  [{p}] {key}: ' + (f'{val} (inchangé)' if old == val else f'{old if old is not None else "(absent)"} -> {val}'))
    print(f'{changed} changement(s) sur {len(steps)}')
    if a.dry_run: return 0
    env = {**os.environ, 'HERMES_HOME': str(root)} if a.hermes_home and root else None   # cible la racine demandée, pas la Hermes installée
    code = apply_to_hermes(exe, steps, a.profile, run, env)
    if code == 0: print('définitif : écrit dans Hermes.')
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('select', 'update'):
        s = sub.add_parser(name)
        s.add_argument('--weights', help='fichier JSON exporté par la page (défaut : poids par défaut)')
        s.add_argument('--data', help='fichier de données (défaut : data.json pour nous, data-<provider>.json sinon)')
        s.add_argument('--provider', action='append', choices=sorted(catalog.PROVIDERS) + ['all'], help='provider des modèles, répétable ou « all » : tous les providers donnés sont candidats (défaut : providers du fichier de poids, sinon nous)')
        s.add_argument('--delta', type=float, help='écart minimal entre tiers (remplace celui du fichier)')
        if name == 'select': s.add_argument('--format', choices=('json', 'hermes'), default='json')
        else:
            s.add_argument('--live-file', default=str(DATA/'live.json'))
            s.add_argument('--apply', action='store_true', help='sauvegarde définitive dans Hermes (si la CLI est détectée)')
            s.add_argument('--dry-run', action='store_true', help='avec --apply : affiche sans écrire dans Hermes')
            s.add_argument('--profile', action='append', help='profil Hermes ciblé (répétable, défaut : default)')
            s.add_argument('--all', action='store_true', help='tous les profils d\'un coup')
            s.add_argument('--hermes', help='chemin de la CLI hermes')
            s.add_argument('--hermes-home', help='racine Hermes (défaut : détectée)')
    rf = sub.add_parser('refresh', help="régénère le catalogue d'un provider")
    rf.add_argument('--provider', choices=sorted(catalog.PROVIDERS), required=True)
    rf.add_argument('--scores', default=str(DATA/'llmstats.txt'), help='scores LLM-Stats (name|score|reasoning|coding|agents|vision|tools)')
    rf.add_argument('--catalog-file', help='JSON du catalogue déjà téléchargé (sinon GET ; clé dans NOUS_API_KEY / OPENROUTER_API_KEY)')
    rf.add_argument('--out')
    sv = sub.add_parser('serve', help='sert la page web et son API de calcul en local')
    sv.add_argument('--port', type=int, default=8765)
    sv.add_argument('--weights', help='fichier de poids lu au démarrage et mis à jour par la page (défaut : roster-weights.json)')
    sv.add_argument('--hermes-home', help='racine Hermes (défaut : détectée)')
    pr = sub.add_parser('profiles'); pr.add_argument('--hermes-home'); pr.add_argument('--out', help="écrit ce fichier JSON (à importer dans la page)")
    a = ap.parse_args(argv)
    if a.cmd == 'update': a.profile = a.profile or ['default']
    try:
        return {'select': cmd_select, 'update': cmd_update, 'profiles': cmd_profiles, 'refresh': cmd_refresh, 'serve': cmd_serve}[a.cmd](a)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'erreur : {e}', file=sys.stderr); return 1


if __name__ == '__main__':
    sys.exit(main())
