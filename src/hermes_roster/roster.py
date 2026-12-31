"""Hermes Roster on the command line, run as `hermes roster <command>` (see `__init__.py` at the root of the plugin).

Two save levels:
  live        (default) `update` writes live.json (weights + selection). Temporary, does not touch Hermes.
  permanent   `update --apply` also writes to Hermes (see hermes.py), only if the hermes CLI is detected:
              auxiliary.<slot>.{provider,model,fallback_chain} and model_aliases.<alias>.{provider,model}.
"""
import argparse, json, sys, time
from pathlib import Path

from . import app, autopilot, catalog, hermes, service, store, web
from .api import Api
from .engine import Engine, check_staff_key
from .providers import new_refresh


def weights_file(a):
    """Weights file of the CLI options `a`: --weights, else <data>/roster-weights.json."""
    if a.weights: return Path(a.weights)
    return store.default_weights()


def provider_list(v):
    """argparse type of --providers: 'a,b,c' -> ['a', 'b', 'c'] (duplicates dropped); each must be a known provider or 'all'."""
    out = list(dict.fromkeys(x.strip() for x in v.split(',') if x.strip()))
    bad = [x for x in out if x != 'all' and x not in catalog.PROVIDERS]
    if bad or not out: raise argparse.ArgumentTypeError('unknown provider: ' + ', '.join(bad or ['(empty list)']) + ' (known: ' + ', '.join(catalog.PROVIDERS) + ')')
    return out


AXES = {'reasoning': 0, 'preference': 1, 'coding': 2, 'agents': 3, 'vision': 4, 'longctx': 5, 'long_context': 5, 'domains': 6, 'economy': 7}


def names_list(v):
    """argparse type of --profiles: 'a,b,c' -> ['a', 'b', 'c'] (duplicates dropped)."""
    out = list(dict.fromkeys(x.strip() for x in v.split(',') if x.strip()))
    if not out: raise argparse.ArgumentTypeError('empty list')
    return out


def axis_overrides(pairs):
    """`--axis coding=0.5 --axis economy=0.2` -> {2: 0.5, 7: 0.2}; ValueError on an unknown axis or a bad number."""
    out = {}
    for p in pairs or []:
        if '=' not in p: raise ValueError(f'--axis expects name=value, got {p!r}')
        k, v = p.split('=', 1)
        name = k.strip().lower().replace('-', '_')
        if name not in AXES: raise ValueError(f'unknown axis {k.strip()!r}; one of: ' + ', '.join(sorted(set(AXES) - {'long_context'})))
        try: val = float(v)
        except ValueError: raise ValueError(f'--axis {k.strip()}: {v.strip()!r} is not a number')
        if val < 0: raise ValueError(f'--axis {k.strip()}: a weight cannot be negative')
        if val > 1: raise ValueError(f'--axis {k.strip()}: a weight is at most 1')
        out[AXES[name]] = val
    return out


def apply_axes(cfg, ov, names, base):
    """Writes the `--axis` overrides into the weights of the named profiles — the config's weights when it has some, the profile's calibrated weights otherwise — for this run only."""
    profs = cfg.setdefault('profiles', {})
    for name in names:
        w = list((profs.get(name) or {}).get('weights') or base(name))
        for i, v in ov.items(): w[i] = v
        profs.setdefault(name, {})['weights'] = w
    return cfg


def staff_overrides(pairs):
    """`--set team.review` -> ['team.review']: the staff keys to elect for this run. ValueError on a bad key (see `engine.check_staff_key`)."""
    out = []
    for p in pairs or []:
        key = p.strip()
        check_staff_key(key)
        if key not in out: out.append(key)
    return out


def load(a, extra=(), aux=()):
    """(weights config, selection) for the CLI options `a`: providers, weights file, delta, `--axis` overrides, extra profiles and default slots."""
    path = weights_file(a)
    cfg = json.loads(path.read_text(encoding='utf-8')) if a.weights or path.is_file() else {'version': 1}
    providers = store.pick_providers(a.providers or cfg.get('providers') or cfg.get('provider') or [k for k in app.hermes_providers(getattr(a, 'hermes_home', None)) if store.data_path(k).is_file()] or ['nous'])
    data = store.merged_data(providers, a.data if len(providers) == 1 else None)
    free_only = [k for k in store.pick_providers(getattr(a, 'free_only', None) or cfg.get('free_only') or []) if k in providers] if (getattr(a, 'free_only', None) or cfg.get('free_only')) else []
    if a.delta is not None: cfg['delta'] = a.delta
    eng = Engine(data, free_only)
    eng.add_profiles(extra)
    if getattr(a, 'axis', None):
        named = [p for p in (getattr(a, 'profiles', None) or []) if p]
        apply_axes(cfg, axis_overrides(getattr(a, 'axis', None)), named or list(cfg.get('profiles') or eng.PW), lambda n: eng.def_w('p', n)[:8])
    if aux and cfg.get('aux') is None:
        cfg['aux'] = {k: {'weights': eng.def_w('a', k)[:8], 'sat': eng.def_w('a', k)[8]} for k in aux}
    pov = staff_overrides(getattr(a, 'set', None))
    for k in pov: cfg.setdefault('staff', {}).setdefault(k, {})
    cfg.pop('provider', None)
    cfg['providers'] = providers
    cfg['free_only'] = free_only
    return cfg, eng.run_selection(cfg)


def staff_fragment(staff):
    """YAML lines of the elected staff keys, written at the root of config.yaml: one mother key per branch, the elected model under `model` (under `default` for the key `model`; the key `cron` writes `model` and `model_provider`) and its provider."""
    tree = {}
    for key in sorted(staff or {}):
        r = staff[key]
        if not r: continue
        node = tree
        segs = key.split('.')
        for s in segs[:-1]: node = node.setdefault(s, {})
        node[segs[-1]] = ('card', r, key)
    lines = []
    def rec(node, ind):
        for k, v in node.items():
            if isinstance(v, dict) and v: lines.append(f'{ind}{k}:'); rec(v, ind + '  ')
            else:
                r = v[1]
                lines.append(f'{ind}{k}:')
                lines.append(f"{ind}  {'default' if v[2] == 'model' else 'model'}: {r['id']}")
                lines.append(f"{ind}  {'model_provider' if v[2] == 'cron' else 'provider'}: {hermes.hermes_provider(r)}")
    rec(tree, '')
    return lines


def fragment(res):
    out = [f"# generated by roster.py, minimum gap {res['delta']:g}", 'auxiliary:']
    for slot, r in res['auxiliary'].items():
        if slot not in hermes.SKIP_SLOTS and r:
            out += [f'  {slot}:', f'    provider: {hermes.hermes_provider(r)}', f"    model: {r['id']}"]
            if r.get('chain'): out += ['    fallback_chain:'] + [l for c in r['chain'] for l in (f"      - provider: {catalog.PROVIDERS[c['src']].hermes}", f"        model: {c['id']}")]
    for p, t in res['profiles'].items():
        out += ['', f'# profile {p}', 'model_aliases:']
        for tier in res['aliases']:
            if t.get(tier): out += [f'  {tier}:', f'    model: {t[tier]["id"]}', f'    provider: {hermes.hermes_provider(t[tier])}']
    if res.get('staff') and any(res['staff'].values()):
        out += [''] + staff_fragment(res['staff'])
    return '\n'.join(out)


def cmd_select(a):
    _, res = load(a)
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == 'json' else fragment(res))
    return 0


def cmd_autopilot(a):
    """Shows (`--status`), switches off (`--stop`) or sets and switches on the autopilot that the Hermes gateway runs."""
    path = autopilot.state_path(store.default_weights())
    if a.stop: autopilot.configure(path, {'enabled': False})
    elif not a.status:
        given = {'minutes': a.minutes, 'profiles': a.profiles, 'scores_hours': a.scores_every}
        autopilot.configure(path, {'enabled': True, **{k: v for k, v in given.items() if v is not None}}, [p['name'] for p in hermes.discover_profiles(hermes.hermes_root())])
    st = autopilot.read(path)
    when = lambda t: time.strftime('%Y-%m-%d %H:%M', time.localtime(t))
    print(f"autopilot: {'on' if st['enabled'] else 'off'}, every {st['minutes']} min, profiles {', '.join(st['profiles'])}, " + ('gateway running' if st['running'] else 'no gateway runs it: start `hermes gateway` with the plugin enabled'))
    print(f"  scores: {'every %g h' % (st['scores_every'] / 3600) if st['scores_every'] else 'never'}, last refresh {when(st['last_scores']) if st['last_scores'] else 'never'}")
    print(f"  last pass: {st['last_result'] or 'none'}")
    print(f"  next pass: {('due now' if st['next_run'] <= time.time() else when(st['next_run'])) if st['enabled'] else 'not scheduled'}")
    return 0


def cmd_serve(a):
    """Serves the page on a local port until Ctrl+C, unless the plugin settings disable it."""
    settings = getattr(a, 'settings', None)
    if settings is not None and (settings.get('serve') or {}).get('enabled', False) is not True:
        print('error: serve.enabled is false; enable it in the Hermes plugin settings', file=sys.stderr)
        return 1
    with web.server(Api(store.default_weights()), a.port, a.lan) as httpd:
        print(f'Hermes Roster: http://127.0.0.1:{httpd.server_address[1]}/  (Ctrl+C to stop)' + ('\nOpen to the network without a sign-in: whoever reaches this port can change the Hermes config' if a.lan else ''), flush=True)
        try: httpd.serve_forever()
        except KeyboardInterrupt: pass
    return 0


def cmd_serve_service(a):
    """Reconciles the optional systemd user service with the Hermes plugin settings."""
    settings = getattr(a, 'settings', None)
    if settings is None:
        print('error: serve-service reads the Hermes plugin settings; run `hermes roster serve-service`', file=sys.stderr)
        return 1
    try: message = service.sync(settings)
    except (OSError, RuntimeError, ValueError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print(message)
    return 0


def cmd_refresh_scores(a):
    """Rewrites the scores file (see `app.update_scores`), reading again only the models older than --max-age days, or every one of them with --all. Run `refresh` afterwards to rebuild the data. Exit code 1 on failure."""
    try: print(app.update_scores(0 if a.all else a.max_age, a.scores))
    except RuntimeError as e: print(f'error: {e}', file=sys.stderr); return 1
    return 0


def cmd_refresh(a):
    """Refreshes the given providers; without --providers, those the Hermes config uses, else every known provider. A failing provider does not stop the others; exit code 1 if any failed."""
    wanted = list(catalog.PROVIDERS) if 'all' in (a.providers or []) else a.providers
    if len(wanted or []) != 1 and (a.catalog_file or a.out):
        print('--catalog-file and --out need exactly one provider in --providers', file=sys.stderr); return 2
    scores = Path(a.scores or app.scores_path())
    if not scores.is_file():
        print(f'scores file not found: {scores} (run refresh-scores, or give the file with --scores; see docs/user/cli.md)', file=sys.stderr); return 3
    failed = []
    new_refresh()
    for provider in (wanted or app.hermes_providers(a.hermes_home) or list(catalog.PROVIDERS)):
        try: print(app.refresh_provider(provider, scores, a.catalog_file, a.out))
        except Exception as e: failed.append(provider); print(f'{provider}: refresh failed: {e}', file=sys.stderr)
    return 1 if failed else 0


def cmd_profiles(a):
    root = hermes.hermes_root(a.hermes_home)
    found = hermes.discover_profiles(root)
    if not found: print('no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    txt = json.dumps({'version': 1, 'hermes_profiles': found, 'hermes_aux': hermes.discover_aux(root)}, indent=2, ensure_ascii=False)
    if a.out: Path(a.out).write_text(txt, encoding='utf-8'); print(f'{len(found)} profile(s) -> {a.out}')
    else: print(txt)
    return 0


def cmd_update(a, run=hermes.run_quiet):
    root = hermes.hermes_root(a.hermes_home)
    found = hermes.discover_profiles(root)
    if a.all and not found: print('--all: no Hermes profile detected (--hermes-home?)', file=sys.stderr); return 3
    profiles = [p['name'] for p in found] if a.all else a.profiles or ['default']
    cfg, res = load(a, [p['name'] for p in found] + profiles, hermes.discover_aux(root))
    if found: cfg['hermes_profiles'] = found
    live = Path(a.live_file or store.data_dir()/'live.json')
    live.write_text(json.dumps({'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'config': cfg, 'selection': res}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'live: {live} ({len(res["customized"])} customized entity(ies), gap {res["delta"]:g})')
    if not a.apply: return 0
    try: r = hermes.apply_selection(res, profiles, a.hermes_home, a.hermes, a.dry_run, run, backup_keep=a.backup_keep, backup_max_age=a.backup_max_age)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print(f'hermes: {r["hermes"]}\nprofiles: {", ".join(profiles)} · {len(r["rows"])} settings' + (' · dry-run' if a.dry_run else ''))
    for x in r['rows']:
        print(f'  [{x["profile"]}] {x["key"]}: ' + (f'{x["value"]} (unchanged)' if not x['changed'] else f'{x["old"] if x["old"] is not None else "(missing)"} -> {x["value"]}'))
    print(f'{r["changed"]} change(s) out of {len(r["rows"])}')
    if r['applied']:
        store.atomic_json(store.snapshot_path(weights_file(a)), cfg)
        print('permanent: written to Hermes.')
    return 0


def cmd_remove(a):
    root = hermes.hermes_root(a.hermes_home)
    if not root: print('no Hermes root found (--hermes-home?)', file=sys.stderr); return 3
    try: done, lines = hermes.remove_entries(root, a.type, a.name, None if a.all else (a.profiles or ['default']), a.backup_keep, a.backup_max_age)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print('\n'.join(lines))
    print(f'{done} profile(s) updated')
    return 0 if done else 1


def cmd_backups(a):
    root = hermes.hermes_root(a.hermes_home)
    entries = [e for e in hermes.list_backups_all() if not a.profiles or e[0] in a.profiles]
    if not entries:
        print('no backups'); return 0
    current = None
    for prof, path, ts, size in entries:
        if prof != current:
            current = prof
            cfg = hermes.config_file(root, prof) if root else '-'
            print(f'{prof} ({cfg}):')
        print(f'  {ts}  {size:>7}  {path}')
    return 0


def cmd_restore(a):
    root = hermes.hermes_root(a.hermes_home)
    if not root: print('no Hermes root found (--hermes-home?)', file=sys.stderr); return 3
    try: config, src, prev = hermes.restore_backup(root, a.profile, a.backup, a.backup_keep, a.backup_max_age, a.dry_run)
    except hermes.ApplyError as e: print(e, file=sys.stderr); return e.code
    print(f'{"would restore" if a.dry_run else "restored"} {a.profile}: {src} -> {config}' + (f' (previous config backed up: {prev})' if prev else ''))
    return 0


def cmd_revert(a):
    """Puts the weights of the given profiles and slots, and the given staff keys, in the weights file back to the values saved by the last write to Hermes (see `store.snapshot_path`). An entity missing from that snapshot returns to its default. With no --profiles, no --slot and no --key, every profile, slot and key is reverted. Exit code 3 when nothing was ever saved."""
    w = weights_file(a); snap = store.snapshot_path(w)
    if not snap.is_file(): print(f'nothing saved yet ({snap.name} missing): write to Hermes first', file=sys.stderr); return 3
    cur = json.loads(w.read_text(encoding='utf-8')) if w.is_file() else {'version': 2}
    old = json.loads(snap.read_text(encoding='utf-8'))
    everything = not (a.profiles or a.slot or a.key)
    for sect, ids in (('profiles', a.profiles or []), ('aux', a.slot or [])):
        if everything: ids = sorted(set(cur.get(sect, {})) | set(old.get(sect, {})))
        elif ids and sect not in cur and sect == 'aux': print('the weights file has no aux section: slots keep their defaults', file=sys.stderr); continue
        for i in ids:
            if i in old.get(sect, {}): cur.setdefault(sect, {})[i] = old[sect][i]
            else: cur.get(sect, {}).pop(i, None)
    keys = a.key or []
    if everything: keys = sorted(set(cur.get('staff', {})) | set(old.get('staff', {})))
    for k in keys:
        if k in old.get('staff', {}): cur.setdefault('staff', {})[k] = old['staff'][k]
        elif cur.get('staff'): cur['staff'].pop(k, None)
    store.atomic_json(w, cur)
    print(f'{w}: reverted {"everything" if everything else ", ".join((a.profiles or []) + (a.slot or []) + (a.key or []))} to the weights of the last write to Hermes')
    return 0


def parser(settings=None):
    """The parser of every command; `__init__.py` at the root of the plugin declares its options to Hermes, which reads `--profile` itself: hence `--profiles` everywhere.

    `settings` is the plugin's nested serve settings (`enabled`, `port`, `lan`), used by `serve` and `serve-service`."""
    ap = argparse.ArgumentParser(prog='hermes roster', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name, text in (('select', 'compute and print the selection (json | hermes), save nothing'), ('update', 'compute the selection into live.json; with --apply, write it into Hermes')):
        s = sub.add_parser(name, help=text)
        s.add_argument('--weights', help='weights file (default: <data>/roster-weights.json)')
        s.add_argument('--data', help='data file (default: <data>/data-<provider>.json)')
        s.add_argument('--providers', type=provider_list, help='comma-separated models providers, or "all" (those with a data file): all given providers are candidates (default: providers of the weights file, else those of the Hermes config that have data, else nous)')
        s.add_argument('--free-only', type=provider_list, help='comma-separated providers reduced to their free models in the analysis (overrides the file value; default: none)')
        s.add_argument('--delta', type=float, help='minimum gap between aliases (overrides the file value)')
        s.add_argument('--axis', action='append', metavar='NAME=VALUE', help='set one weight for this run, without touching any file (repeatable): reasoning, preference, coding, agents, vision, longctx, domains, economy')
        s.add_argument('--set', action='append', metavar='KEY', help='elect one staff key for this run, without touching any file (repeatable): 1 to 5 dot-separated segments [a-z0-9][a-z0-9_-]*, written as <key>.model and .provider at the root of config.yaml (the key model writes model.default, the key cron writes cron.model and cron.model_provider)')
        if name == 'select': s.add_argument('--format', choices=('json', 'hermes'), default='json')
        else:
            s.add_argument('--live-file', help='output file (default: <data>/live.json)')
            s.add_argument('--apply', action='store_true', help='permanent save into Hermes (if the CLI is detected)')
            s.add_argument('--dry-run', action='store_true', help='with --apply: print without writing to Hermes')
            s.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
            s.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
            s.add_argument('--profiles', type=names_list, help='comma-separated Hermes profiles to write (default: default)')
            s.add_argument('--all', action='store_true', help='all profiles at once')
            s.add_argument('--hermes', help='path to the hermes CLI')
            s.add_argument('--hermes-home', help='Hermes root (default: detected)')
    rf = sub.add_parser('refresh', help='rebuild the catalog of the given providers, by default those the Hermes config uses')
    rf.add_argument('--providers', type=provider_list, help='comma-separated providers to refresh, or "all" (default: providers found in the Hermes config, else all)')
    rf.add_argument('--hermes-home', help='Hermes root to read the providers from (default: detected)')
    rf.add_argument('--scores', help='LLM Stats scores file (default: <data>/llmstats.json; the older name|score|reasoning|coding|agents|math|search|writing|vision|tools|longctx|finance|legal|health text is read too)')
    rf.add_argument('--catalog-file', help='already downloaded catalog JSON (else GET; key in NOUS_API_KEY / OPENROUTER_API_KEY); requires one provider')
    rf.add_argument('--out', help='output file (default: <data>/data-<provider>.json); requires one provider')
    rs = sub.add_parser('refresh-scores', help='rewrite the LLM Stats scores file from the LLM Stats API (key LLMSTATS_API_KEY, e.g. in .env), then run `refresh`')
    rs.add_argument('--scores', help='scores file to rewrite (default: <data>/llmstats.json; the previous one is kept as .bak)')
    rs.add_argument('--max-age', type=int, default=3, metavar='DAYS', help='read a model again only when it was read more than DAYS ago (default: 3), which keeps the run inside the plan quota; a model never read is always read, so a new one is picked up on the next run')
    rs.add_argument('--all', action='store_true', help='read every model whatever its age, as if --max-age 0: one call per model the API knows, trimmed by the quota left today')
    au = sub.add_parser('autopilot', help='switch on the autopilot (rebuild the data and write the saved plan on a period) that the Hermes gateway runs')
    au.add_argument('--minutes', type=int, help='period between two passes, in minutes (15 to 1440; default: the saved period)')
    au.add_argument('--profiles', type=names_list, help='comma-separated Hermes profiles written at each pass (default: the saved list)')
    au.add_argument('--scores-every', type=float, help='hours between two refreshes of the LLM Stats scores (0 to never; default: the saved value, 24 on a new plan)')
    au.add_argument('--status', action='store_true', help='print the state of the autopilot and change nothing')
    au.add_argument('--stop', action='store_true', help='switch the autopilot off')
    sv = sub.add_parser('serve', help='serve the page on a local port, in addition to the Hermes tab')
    serve_settings = (settings or {}).get('serve') or {}
    port = serve_settings.get('port')
    lan = serve_settings.get('lan')
    sv.add_argument('--port', type=int, default=8765 if port is None else int(port), help=f'port to listen on (default: {8765 if port is None else port})')
    sv.add_argument('--lan', action='store_true', default=bool(lan) if lan is not None else False, help='listen on all interfaces (0.0.0.0) instead of 127.0.0.1; there is no sign-in, so whoever reaches the port has full access (default: the plugin setting serve.lan, false)')
    sub.add_parser('serve-service', help='create, update or remove the systemd user service from the plugin serve settings')
    rv = sub.add_parser('revert', help='put weights back to those of the last write to Hermes (all profiles and slots unless --profiles, --slot or --key is given)')
    rv.add_argument('--weights', help='weights file (default: <data>/roster-weights.json)')
    rv.add_argument('--hermes-home', help='Hermes root (default: detected)')
    rv.add_argument('--profiles', type=names_list, help='comma-separated profiles to revert')
    rv.add_argument('--slot', action='append', help='auxiliary slot to revert (repeatable)')
    rv.add_argument('--key', action='append', help='staff key to revert (repeatable, e.g. team.review)')
    rm = sub.add_parser('remove', help='remove an alias, an auxiliary slot or a staff key from the Hermes configs (with backup)')
    rm.add_argument('type', choices=['alias', 'aux', 'staff'])
    rm.add_argument('name')
    rm.add_argument('--profiles', type=names_list, help='comma-separated Hermes profiles (default: default)')
    rm.add_argument('--all', action='store_true')
    rm.add_argument('--hermes-home')
    rm.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
    rm.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
    br = sub.add_parser('backups', help='list the config.yaml backups (in the data folder)')
    br.add_argument('--profiles', type=names_list, help='comma-separated profiles to list (default: all)')
    br.add_argument('--hermes-home')
    rs = sub.add_parser('restore', help='restore a config.yaml from a backup')
    rs.add_argument('profile', nargs='?', default='default')
    rs.add_argument('--backup', required=True, help='index from `hermes roster backups`, a backup filename, or a full path')
    rs.add_argument('--hermes-home')
    rs.add_argument('--backup-keep', type=int, metavar='N', help='backups kept per config file (0 = unlimited; default: 10 or ROSTER_BACKUP_KEEP)')
    rs.add_argument('--backup-max-age', type=float, metavar='DAYS', help='delete backups older than DAYS days (0 = no age limit; default: 0 or ROSTER_BACKUP_MAX_AGE)')
    rs.add_argument('--dry-run', action='store_true', help='print what would be restored without writing')
    pr = sub.add_parser('profiles', help='list the detected Hermes profiles and their descriptions'); pr.add_argument('--hermes-home'); pr.add_argument('--out', help='write this JSON file (to import into the page)')
    return ap


def main(argv=None, settings=None):
    """CLI entry; `settings` carries the nested plugin serve settings when Hermes invokes the command."""
    a = parser(settings).parse_args(argv)
    a.settings = settings
    store.ensure_layout(hermes_root=hermes.hermes_root(getattr(a, 'hermes_home', None)))
    try:
        return {'select': cmd_select, 'update': cmd_update, 'profiles': cmd_profiles, 'remove': cmd_remove, 'backups': cmd_backups, 'restore': cmd_restore, 'refresh': cmd_refresh, 'refresh-scores': cmd_refresh_scores, 'autopilot': cmd_autopilot, 'serve': cmd_serve, 'serve-service': cmd_serve_service, 'revert': cmd_revert}[a.cmd](a)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'error: {e}', file=sys.stderr); return 1


if __name__ == '__main__':
    sys.exit(main())