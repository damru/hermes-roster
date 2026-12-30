"""The work behind the CLI, the page and the autopilot: refresh the data, select, write to Hermes. No argparse, no HTTP, nothing printed."""
import json
import time
from pathlib import Path

from . import catalog, hermes, llmstats, store
from .engine import Engine
from .providers import new_refresh


def scores_path():
    """The LLM Stats scores file: `<data>/llmstats.json`."""
    return store.data_dir()/'llmstats.json'


def hermes_providers(hermes_home=None):
    """Known providers (see providers.py) that the Hermes config uses, in catalog order; [] when no Hermes root is found or none matches."""
    names = hermes.configured_providers(hermes.hermes_root(hermes_home))
    return [k for k, p in catalog.PROVIDERS.items() if p.hermes in names]


def hermes_info():
    """What the page shows of the Hermes install: whether its CLI is found, the providers it uses, its profiles and its auxiliary slots."""
    root = hermes.hermes_root()
    return {'detected': bool(hermes.find_hermes()), 'providers': hermes_providers(), 'profiles': hermes.discover_profiles(root), 'aux': hermes.discover_aux(root)}


def refresh_provider(provider, scores, catalog_file=None, out=None):
    """Rebuilds data-<provider>.json from the provider catalog (API or `catalog_file`) and the LLM Stats scores; returns the lines that say what was done."""
    p = catalog.PROVIDERS[provider]
    lines = []
    if catalog_file: cat = json.loads(Path(catalog_file).read_text(encoding='utf-8'))
    else:
        key = p.key_env and store.env(p.key_env)
        lines.append(f'GET {p.url} ' + ('with key' if key else f'without key ({p.key_env} not set)' if p.key_env else 'without key'))
        cat = catalog.fetch(provider, key)
    d = catalog.build(provider, cat, Path(scores).read_text(encoding='utf-8'))
    d['fetched_at'] = time.strftime('%Y-%m-%d')
    target = store.data_path(provider, out)
    store.atomic_json(target, d)
    lines.append(f"{target}: {d['n_scored']} models scored out of {d['n_nous']} entries ({', '.join(f'{k} {v}' for k, v in d['log'].items())})")
    return '\n'.join(lines)


def refresh(names):
    """Rebuilds the data of the given providers; returns what was done. RuntimeError with the reason at the first failure."""
    if not scores_path().is_file(): raise RuntimeError(f'scores file not found: {scores_path()} (LLM Stats scores, see docs/user/cli.md)')
    new_refresh()
    done = []
    for k in names:
        try: done.append(refresh_provider(k, scores_path()))
        except Exception as e: raise RuntimeError(f'{k}: refresh failed: {e}') from e
    return '\n'.join(done)


def unrated_names():
    """Names of the models the provider catalogs serve, taken from the `unrated` lists of the data files: the API's own list drives the refresh, these are only reported when LLM Stats does not know them."""
    names = []
    for f in sorted(store.data_dir().glob('data-*.json')):
        try: names += [u['name'] for u in json.loads(f.read_text(encoding='utf-8')).get('unrated') or []]
        except (OSError, ValueError): continue
    return names


def update_scores(max_age, scores=None):
    """Rewrites the scores file from the LLM Stats API (key LLMSTATS_API_KEY), reading again only the models older than `max_age` days (0: every one); the previous file is kept as `<file>.bak`. Returns what was done; RuntimeError on failure."""
    f = Path(scores or scores_path())
    text, log = llmstats.refresh_scores(store.env('LLMSTATS_API_KEY'), f.read_text(encoding='utf-8') if f.is_file() else '', extra_names=unrated_names(), max_age=max_age)
    if f.is_file(): f.replace(f.with_name(f.name + '.bak'))
    f.write_text(text, encoding='utf-8')
    return f'{f}: {log}'


def refresh_scores():
    """The page's Refresh scores button: reads every model whatever its age (an explicit request), then rebuilds the data of every provider that has a data file."""
    return update_scores(0) + '\n' + refresh([k for k in catalog.PROVIDERS if store.data_path(k).is_file()])


def autopilot_scores():
    """The scores refresh of an autopilot pass: only the models read more than 7 days ago; returns the sentence shown in the pass result."""
    return 'scores refreshed · ' + ' '.join(update_scores(7).split()).rsplit(': ', 1)[-1][:200]


def save_scores_key(key):
    """Stores the LLM Stats key the page submits in roster's `.env` file (mode 600), where the next refresh reads it; the key is never logged nor returned. A single token of 8 to 200 characters is expected."""
    if not isinstance(key, str): raise ValueError('key: string expected')
    key = key.strip()
    if not 8 <= len(key) <= 200 or any(c.isspace() for c in key): raise ValueError('key: a single token of 8 to 200 characters expected')
    store.set_env_var(store.env_file(), 'LLMSTATS_API_KEY', key)


def select(cfg, names):
    """The selection of the saved plan `cfg` over the given providers, for the profiles it lists, else those of the Hermes install."""
    eng = Engine(store.merged_data(names), [k for k in (cfg.get('free_only') or []) if k in names])
    eng.add_profiles([p['name'] for p in cfg.get('hermes_profiles') or hermes.discover_profiles(hermes.hermes_root())])
    return eng.run_selection({**cfg, 'providers': names})


def apply(res, profiles, dry_run=False, progress=None):
    """Previews or writes a selection to the given Hermes profiles (see `hermes.apply_selection`)."""
    return hermes.apply_selection(res, profiles, dry_run=dry_run, progress=progress)


def remove(doc):
    """Removes an alias, a slot or a staff key from the Hermes configs: {type, name, profiles?, all?} -> {ok, removed, out}. With all:true, ok is true once the operation completed, even when the key was not in any config (removed 0); otherwise ok means something was removed."""
    root = hermes.hermes_root()
    if not root: raise ValueError('no Hermes root found')
    done, lines = hermes.remove_entries(root, doc.get('type', 'alias'), str(doc.get('name', '')), None if doc.get('all') else (doc.get('profiles') or ['default']))
    return {'ok': done > 0 or bool(doc.get('all')), 'removed': done, 'out': '\n'.join(lines)}
