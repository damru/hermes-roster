"""The optional standalone page as a systemd user service.

The Hermes gateway reconciles the unit from `plugins.entries.roster.settings.serve`.
Enabling writes and starts `roster-serve.service`; disabling stops, disables and removes it.
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import hermes

UNIT = 'roster-serve.service'
log = logging.getLogger(__name__)


def normalize(settings):
    """Validated `serve` settings: enabled, TCP port and LAN flag."""
    serve = (settings or {}).get('serve') or {}
    enabled = serve.get('enabled', False)
    if not isinstance(enabled, bool): raise ValueError('serve.enabled must be a boolean')
    port = serve.get('port')
    port = 8765 if port is None else port
    if isinstance(port, bool): raise ValueError('serve.port must be an integer from 1 to 65535')
    try: port = int(port)
    except (TypeError, ValueError): raise ValueError('serve.port must be an integer from 1 to 65535')
    if not 1 <= port <= 65535: raise ValueError('serve.port must be an integer from 1 to 65535')
    lan = serve.get('lan')
    lan = False if lan is None else lan
    if not isinstance(lan, bool): raise ValueError('serve.lan must be a boolean')
    return {'enabled': enabled, 'port': port, 'lan': lan}


def unit_path(env=None):
    """The user unit path, under `XDG_CONFIG_HOME` when set, else `~/.config`."""
    env = os.environ if env is None else env
    base = Path(env.get('XDG_CONFIG_HOME') or Path.home()/'.config')
    return base/'systemd'/'user'/UNIT


def quote(value):
    """One systemd command or environment argument, with specifiers and quotes escaped."""
    text = str(value)
    if '\n' in text or '\r' in text: raise ValueError('a systemd value cannot contain a newline')
    return '"' + text.replace('%', '%%').replace('\\', '\\\\').replace('"', '\\"') + '"'


def unit_text(executable, settings, env=None):
    """The complete unit for an executable and validated serve settings."""
    env = os.environ if env is None else env
    cfg = normalize(settings)
    command = [executable, 'roster', 'serve', '--port', cfg['port']]
    if cfg['lan']: command.append('--lan')
    lines = ['[Unit]', 'Description=Hermes Roster standalone page', 'After=network.target', '', '[Service]', 'Type=simple',
             'ExecStart=' + ' '.join(quote(part) for part in command), 'Restart=always', 'RestartSec=3']
    lines += [f'Environment={quote(key + "=" + env[key])}' for key in ('HERMES_HOME', 'XDG_DATA_HOME') if env.get(key)]
    lines += ['', '[Install]', 'WantedBy=default.target', '']
    return '\n'.join(lines)


def call(run, command):
    """Run one system command and raise a short error when it fails."""
    try: result = run(command, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired: raise RuntimeError(f'{command[0]} timed out')
    if result.returncode:
        detail = (result.stderr or result.stdout or '').strip()
        raise RuntimeError(f'{command[0]} {command[-1]} failed' + (f': {detail}' if detail else ''))
    return result


def roster_hermes(run):
    """The first Hermes executable whose roster plugin declares `serve-service`."""
    for candidate in hermes.hermes_candidates():
        if not Path(candidate).is_file(): continue
        try: result = run([candidate, 'roster', '--help'], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired): continue
        if result.returncode == 0 and 'serve-service' in (result.stdout or '') + (result.stderr or ''): return candidate
    raise RuntimeError('no Hermes executable with the updated roster plugin found (PATH, HERMES_BIN, HERMES_HOME/bin)')


def write_unit(path, text):
    """Atomically replace a unit file, creating its parent directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix=path.name + '.', delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(text)
    try: os.replace(temporary, path)
    finally: temporary.unlink(missing_ok=True)


def disable(path, run):
    """Stop, disable and delete the managed unit; do nothing when it is already absent."""
    if not path.is_file(): return f'{UNIT}: disabled (no unit)'
    call(run, ['systemctl', '--user', 'daemon-reload'])
    call(run, ['systemctl', '--user', 'disable', '--now', UNIT])
    path.unlink()
    call(run, ['systemctl', '--user', 'daemon-reload'])
    return f'{UNIT}: stopped, disabled and removed'


def sync(settings, run=None, env=None):
    """Reconcile the systemd user unit with the plugin settings and return a short status."""
    run = run or hermes.run_quiet
    env = os.environ if env is None else env
    path = unit_path(env)
    serve = (settings or {}).get('serve') or {}
    enabled = serve.get('enabled', False)
    if not isinstance(enabled, bool): raise ValueError('serve.enabled must be a boolean')
    if not enabled: return disable(path, run)
    if not sys.platform.startswith('linux'): raise RuntimeError('the roster service requires Linux with systemd')
    cfg = normalize(settings)
    executable = roster_hermes(run)
    text = unit_text(executable, {'serve': cfg}, env)
    previous = path.read_text(encoding='utf-8') if path.is_file() else None
    changed = previous != text
    if changed:
        write_unit(path, text)
        call(run, ['systemctl', '--user', 'daemon-reload'])
    call(run, ['loginctl', 'enable-linger'])
    call(run, ['systemctl', '--user', 'enable', UNIT])
    call(run, ['systemctl', '--user', 'restart' if changed else 'start', UNIT])
    return f'{UNIT}: {"restarted" if changed else "started"} on port {cfg["port"]}' + (' (LAN)' if cfg['lan'] else '')


def watch(reader, every=5, sync_fn=None):
    """Reconcile immediately, then after every settings change; retry failures and return the thread stop function."""
    stop = threading.Event()
    synchronize = sync_fn or sync

    def loop():
        previous = None
        while not stop.is_set():
            try:
                settings = reader()
                marker = json.dumps(settings, sort_keys=True, default=str)
                if marker != previous:
                    synchronize(settings)
                    previous = marker
            except Exception:
                previous = None
                log.exception('roster serve service')
            stop.wait(every)

    threading.Thread(target=loop, name='roster-serve-settings', daemon=True).start()
    return stop.set
