"""The autopilot: a pass that rebuilds the provider data and writes the saved plan, on a period, in its own process.

It does not need `serve`: the state is a JSON file next to the weights file (`autopilot.json`), and the page only reads it and asks for a start or a stop. The work itself is three callables the caller supplies — `refresh(names)` rebuilds the data, `select(cfg, names)` runs the selection, `apply(res, profiles)` writes to Hermes — so this module holds no engine, no Hermes and no HTTP.

One pass also refreshes the scores file, but on its own much slower clock (`scores_every`, 24 hours by default, 0 disables): a pass every 15 minutes would burn the API quota.
"""
import json
import os
import time
from pathlib import Path

MIN_MINUTES, MAX_MINUTES = 15, 1440
DEFAULT = {'enabled': False, 'minutes': 360, 'profiles': ['default'], 'providers': [], 'scores_every': 86400, 'last_scores': None, 'last_run': None, 'last_result': '', 'last_selection': '', 'pid': None}


def state_path(weights_path):
    """`autopilot.json` next to the weights file: one state per plan, whatever started the daemon."""
    return Path(weights_path).with_name('autopilot.json')


def read(path):
    """The state, with the period clamped to 15..1440 minutes, the next pass and the liveness of the daemon."""
    st = dict(DEFAULT)
    p = Path(path)
    if p.is_file():
        try: st.update(json.loads(p.read_text(encoding='utf-8')) or {})
        except (OSError, ValueError): pass
    try: st['minutes'] = max(MIN_MINUTES, min(MAX_MINUTES, int(st.get('minutes') or 360)))
    except (TypeError, ValueError): st['minutes'] = 360
    try: st['scores_every'] = max(0, min(7 * 86400, int(st.get('scores_every') if st.get('scores_every') is not None else 86400)))
    except (TypeError, ValueError): st['scores_every'] = 86400
    st['next_run'] = (st.get('last_run') or 0) + st['minutes'] * 60
    st['running'] = alive(st.get('pid'))
    return st


def write(path, st):
    """Atomic write of the state, without the two computed keys."""
    p = Path(path)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps({k: v for k, v in st.items() if k not in ('next_run', 'running')}, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, p)


def alive(pid):
    """True when the pid belongs to a living process."""
    if not pid: return False
    try: os.kill(int(pid), 0); return True
    except (OSError, ValueError): return False


def scores_age(days=True):
    """Age of the local LLM Stats file, in whole days by default, or None when it is missing."""
    from . import store
    p = store.data_dir() / 'llmstats.json'
    if not p.is_file(): return None
    return int((time.time() - p.stat().st_mtime) // 86400) if days else round(time.time() - p.stat().st_mtime)


def pass_once(path, weights_path, refresh, select, apply, log=print, refresh_scores=None):
    """One pass: `refresh_scores()` when its own interval elapsed, then `refresh(names)`, `select(cfg, names)`, then `apply(res, profiles)` — skipped when the selection did not change since the previous pass."""
    st = read(path)
    out = []
    try:
        w = Path(weights_path)
        cfg = json.loads(w.read_text(encoding='utf-8')) if w.is_file() else None
        if not cfg: raise RuntimeError('no saved weights: save the plan once before enabling the autopilot')
        names = st['providers'] or cfg.get('providers') or ['nous']
        every = st.get('scores_every') or 0
        if refresh_scores and every and time.time() - (st.get('last_scores') or 0) >= every:
            try:
                msg = refresh_scores()
                st['last_scores'] = time.time()
                out.append(msg or 'scores refreshed')
            except Exception as e:
                out.append(f'scores not refreshed: {e}')
        try: refresh(names); out.append('data rebuilt')
        except Exception as e: out.append(f'data not rebuilt: {e}')
        age = scores_age()
        if age is not None: out.append(f'scores file {age} day(s) old')
        res = select(cfg, names)
        key = json.dumps([res['aliases'], res['profiles'], res['auxiliary'], res['staff']], sort_keys=True)
        if key == st.get('last_selection'):
            out.append('selection unchanged: nothing written')
        else:
            apply(res, st['profiles'])
            st['last_selection'] = key
            out.append('written to ' + ', '.join(st['profiles']))
    except Exception as e:
        out.append('failed: ' + (str(e) or type(e).__name__))
    st['last_run'] = time.time()
    st['last_result'] = time.strftime('%Y-%m-%d %H:%M') + ' · ' + ' · '.join(x for x in out if x)[:2000]
    write(path, st)
    log('autopilot: ' + st['last_result'])
    return st


def tick(path, weights_path, refresh, select, apply, log=print, refresh_scores=None):
    """Runs one pass when the mode is enabled and its period elapsed; the state, or None when nothing was due."""
    st = read(path)
    if not st['enabled'] or time.time() < st['next_run']: return None
    return pass_once(path, weights_path, refresh, select, apply, log=log, refresh_scores=refresh_scores)


def loop(path, weights_path, refresh, select, apply, every=5, log=print, refresh_scores=None):
    """The daemon: one tick every `every` seconds; a failing pass is logged and never stops the loop."""
    st = read(path); st['pid'] = os.getpid(); write(path, st)
    log(f'autopilot: pid {os.getpid()}, every {st["minutes"]} min, profiles {", ".join(st["profiles"])}')
    try:
        while True:
            try: tick(path, weights_path, refresh, select, apply, log=log, refresh_scores=refresh_scores)
            except Exception as e: log(f'autopilot: {e}')
            time.sleep(every)
    finally:
        st = read(path); st['pid'] = None; write(path, st)
