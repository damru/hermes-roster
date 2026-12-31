"""The optional systemd user service, with fake system commands and a temporary unit directory."""
import logging
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))
from hermes_roster import service


class Result:
    def __init__(self, out='', code=0):
        self.stdout, self.stderr, self.returncode = out, '', code


class FakeSystem:
    def __init__(self, executable):
        self.executable = executable
        self.calls = []
        self.active = False

    def run(self, command, **kwargs):
        self.calls.append(command)
        if command == [self.executable, 'roster', '--help']: return Result('serve\nserve-service\n')
        if 'restart' in command or 'start' in command: self.active = True
        if 'disable' in command: self.active = False
        return Result()


def wait_for(condition):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if condition(): return
        time.sleep(0.01)
    raise AssertionError('condition not reached')


tmp = Path(tempfile.mkdtemp())
executable = str(tmp/'hermes')
wrong_executable = str(tmp/'gateway-hermes')
Path(executable).write_text('', encoding='utf-8')
Path(wrong_executable).write_text('', encoding='utf-8')
env = {'XDG_CONFIG_HOME': str(tmp/'config'), 'HERMES_HOME': str(tmp/'hermes home'), 'XDG_DATA_HOME': str(tmp/'data')}
path = service.unit_path(env)
fake = FakeSystem(executable)
real_candidates = service.hermes.hermes_candidates
service.hermes.hermes_candidates = lambda: [wrong_executable, executable]
try:
    assert service.sync({'serve': {'enabled': False}}, fake.run, env) == service.UNIT + ': disabled (no unit)'
    assert not path.exists() and not fake.calls
    enabled = {'serve': {'enabled': True, 'port': 9000, 'lan': True}}
    assert 'restarted on port 9000 (LAN)' in service.sync(enabled, fake.run, env)
    assert fake.calls[:2] == [[wrong_executable, 'roster', '--help'], [executable, 'roster', '--help']]
    text = path.read_text(encoding='utf-8')
    assert 'Restart=always' in text and 'RestartSec=3' in text and 'WantedBy=default.target' in text
    assert '"roster" "serve" "--port" "9000" "--lan"' in text
    assert 'Environment="HERMES_HOME=' in text and 'Environment="XDG_DATA_HOME=' in text
    assert ['loginctl', 'enable-linger'] in fake.calls
    assert ['systemctl', '--user', 'enable', service.UNIT] in fake.calls
    assert fake.calls[-1] == ['systemctl', '--user', 'restart', service.UNIT]
    print('ok service create')

    assert 'started on port 9000' in service.sync(enabled, fake.run, env)
    assert fake.calls[-1] == ['systemctl', '--user', 'start', service.UNIT]
    changed = {'serve': {'enabled': True, 'port': 9001, 'lan': False}}
    service.sync(changed, fake.run, env)
    assert '"--port" "9001"' in path.read_text(encoding='utf-8') and '"--lan"' not in path.read_text(encoding='utf-8')
    assert fake.calls[-1] == ['systemctl', '--user', 'restart', service.UNIT]
    print('ok service start and restart')

    assert service.sync({'serve': {'enabled': False}}, fake.run, env) == service.UNIT + ': stopped, disabled and removed'
    assert not path.exists() and not fake.active
    assert ['systemctl', '--user', 'disable', '--now', service.UNIT] in fake.calls
    assert fake.calls[-1] == ['systemctl', '--user', 'daemon-reload']
    print('ok service remove')

    for bad in ({'serve': {'enabled': True, 'port': 0}}, {'serve': {'enabled': True, 'port': 65536}}, {'serve': {'enabled': 'yes'}}, {'serve': {'enabled': True, 'lan': 'yes'}}):
        try:
            service.sync(bad, fake.run, env)
            raise AssertionError('invalid settings accepted: ' + repr(bad))
        except ValueError: pass
    print('ok service validation')

    current = {'serve': {'enabled': True, 'port': 9123, 'lan': False}}
    stop = service.watch(lambda: current, every=0.01, sync_fn=lambda settings: service.sync(settings, fake.run, env))
    try:
        wait_for(path.is_file)
        assert '"--port" "9123"' in path.read_text(encoding='utf-8')
        current = {'serve': {'enabled': False, 'port': 9123, 'lan': False}}
        wait_for(lambda: not path.exists())
    finally:
        stop()
    print('ok service watcher')

    attempts = []
    def flaky(settings):
        attempts.append(settings)
        if len(attempts) == 1: raise RuntimeError('temporary failure')
    previous_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    stop = service.watch(lambda: {'serve': {'enabled': False}}, every=0.01, sync_fn=flaky)
    try: wait_for(lambda: len(attempts) >= 2)
    finally:
        stop()
        logging.disable(previous_disable)
    assert len(attempts) >= 2
    print('ok service retry')
finally:
    service.hermes.hermes_candidates = real_candidates

print('ok')
