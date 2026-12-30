"""The autopilot: a pass that rebuilds the provider data and writes the saved plan, on a period, in a thread of the Hermes gateway.

Its settings and last result are a JSON file next to the weights file (`autopilot.json`): the page and the CLI only edit it, the gateway reads it every few seconds. One process runs the passes, the one that holds `autopilot.lock`; the others wait for it to go. The work itself is `ops` (the module `app`), so this module holds no engine, no Hermes and no HTTP.

One pass also refreshes the scores file, but on its own much slower clock (`scores_every`, 24 hours by default, 0 disables): a pass every 15 minutes would burn the API quota.
"""
import json
import logging
import os
import threading
import time
from pathlib import Path

from .engine import PNAME
from .store import atomic_json, data_dir

MIN_MINUTES, MAX_MINUTES, MAX_SCORES_HOURS = 15, 1440, 168
DEFAULT = {'enabled': False, 'minutes': 360, 'profiles': ['default'], 'providers': [], 'scores_every': 86400, 'last_scores': None, 'last_run': None, 'last_result': '', 'last_selection': ''}
log = logging.getLogger(__name__)


def state_path(weights_path):
    """`autopilot.json` next to the weights file: one state per plan."""
    return Path(weights_path).with_name('autopilot.json')


def claim(path):
    """The open lock file when this call takes the right to run the passes (close it to give the right back), None when another one has it. The system frees the lock when its process dies."""
    f = open(Path(path).with_name('autopilot.lock'), 'a+b')
    try:
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def running(path):
    """True when a gateway is there to run the passes."""
    f = claim(path)
    if f: f.close()
    return f is None


def read(path):
    """The state, with the period clamped to 15..1440 minutes, the next pass and whether a gateway runs the passes."""
    st = dict(DEFAULT)
    p = Path(path)
    if p.is_file():
        try: st.update({k: v for k, v in json.loads(p.read_text(encoding='utf-8')).items() if k in DEFAULT})
        except (OSError, ValueError, AttributeError): pass
    try: st['minutes'] = max(MIN_MINUTES, min(MAX_MINUTES, int(st.get('minutes') or 360)))
    except (TypeError, ValueError): st['minutes'] = 360
    try: st['scores_every'] = max(0, min(7 * 86400, int(st.get('scores_every') if st.get('scores_every') is not None else 86400)))
    except (TypeError, ValueError): st['scores_every'] = 86400
    st['next_run'] = (st.get('last_run') or 0) + st['minutes'] * 60
    st['running'] = running(p)
    return st


def write(path, st):
    """Atomic write of the state, without the two computed keys."""
    atomic_json(path, {k: v for k, v in st.items() if k in DEFAULT})


def configure(path, changes, known=()):
    """Saves the given settings — `enabled`, `minutes` (15 to 1440), `profiles` (Hermes profile names written at each pass), `scores_hours` (0 to 168, 0: never) — and returns the new state. ValueError on a bad value, or when enabling for a profile missing from `known` (when given). Enabling restarts the schedule: a pass runs at once, the next one a period later."""
    st = read(path)
    if 'enabled' in changes: st['enabled'] = bool(changes['enabled'])
    if 'minutes' in changes:
        m = changes['minutes']
        if isinstance(m, bool) or not isinstance(m, (int, float)) or not MIN_MINUTES <= m <= MAX_MINUTES: raise ValueError(f'minutes: number {MIN_MINUTES}..{MAX_MINUTES}')
        st['minutes'] = int(m)
    if 'profiles' in changes:
        p = changes['profiles']
        if not (isinstance(p, list) and p and all(isinstance(x, str) and PNAME.match(x) for x in p)): raise ValueError('profiles: list of Hermes profile names')
        st['profiles'] = p
    if 'scores_hours' in changes:
        if not 0 <= changes['scores_hours'] <= MAX_SCORES_HOURS: raise ValueError(f'scores refresh: 0..{MAX_SCORES_HOURS} hours')
        st['scores_every'] = int(changes['scores_hours'] * 3600)
    if st['enabled']:
        unknown = [x for x in st['profiles'] if known and x not in known]
        if unknown: raise ValueError('unknown Hermes profile: ' + ', '.join(unknown))
        st.update(last_run=None, last_selection='')
    write(path, st)
    return read(path)


def scores_age():
    """Age of the local LLM Stats file in whole days, or None when it is missing."""
    p = data_dir() / 'llmstats.json'
    if not p.is_file(): return None
    return int((time.time() - p.stat().st_mtime) // 86400)


def pass_once(path, weights_path, ops):
    """One pass: `ops.autopilot_scores()` when its own interval elapsed, then `ops.refresh(names)`, `ops.select(cfg, names)`, then `ops.apply(res, profiles)` — skipped when the selection did not change since the previous pass, or when the autopilot was switched off meanwhile. Only the results are written back, over the settings as they are at the end: a pass lasts minutes and never undoes a change made during it."""
    st = read(path)
    results, out = {}, []
    try:
        w = Path(weights_path)
        cfg = json.loads(w.read_text(encoding='utf-8')) if w.is_file() else None
        if not cfg: raise RuntimeError('no saved weights: save the plan once before enabling the autopilot')
        names = st['providers'] or cfg.get('providers') or ['nous']
        if st['scores_every'] and time.time() - (st['last_scores'] or 0) >= st['scores_every']:
            try:
                out.append(ops.autopilot_scores())
                results['last_scores'] = time.time()
            except Exception as e:
                out.append(f'scores not refreshed: {e}')
        try: ops.refresh(names); out.append('data rebuilt')
        except Exception as e: out.append(f'data not rebuilt: {e}')
        age = scores_age()
        if age is not None: out.append(f'scores file {age} day(s) old')
        res = ops.select(cfg, names)
        key = json.dumps([res['aliases'], res['profiles'], res['auxiliary'], res['staff']], sort_keys=True)
        if key == st['last_selection']:
            out.append('selection unchanged: nothing written')
        elif not read(path)['enabled']:
            out.append('switched off during the pass: nothing written')
        else:
            ops.apply(res, st['profiles'])
            results['last_selection'] = key
            out.append('written to ' + ', '.join(st['profiles']))
    except Exception as e:
        out.append('failed: ' + (str(e) or type(e).__name__))
    results['last_run'] = time.time()
    results['last_result'] = time.strftime('%Y-%m-%d %H:%M') + ' · ' + ' · '.join(out)[:2000]
    write(path, {**read(path), **results})
    log.info('autopilot: %s', results['last_result'])
    return read(path)


def tick(path, weights_path, ops):
    """Runs one pass when the mode is enabled and its period elapsed; the state, or None when nothing was due."""
    st = read(path)
    if not st['enabled'] or time.time() < st['next_run']: return None
    return pass_once(path, weights_path, ops)


def start(path, weights_path, ops, every=5):
    """Starts the thread that runs the passes, one check every `every` seconds, once it holds the lock; returns the function that stops it. A pass under way ends before the lock is given back. A failing pass is logged and never stops the thread."""
    stop = threading.Event()

    def loop():
        lock = claim(path)
        while not lock and not stop.wait(every): lock = claim(path)
        try:
            while not stop.is_set():
                try: tick(path, weights_path, ops)
                except Exception: log.exception('autopilot')
                stop.wait(every)
        finally:
            if lock: lock.close()
    threading.Thread(target=loop, name='roster-autopilot', daemon=True).start()
    return stop.set
