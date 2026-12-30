#!/usr/bin/env python3
"""Capture the documentation screenshots from the real page.

The images under `docs/user/img/` are renders of the page, never drawings: this
script plays the part of the Hermes tab (it loads the page and answers its
messages with the real API) and captures every documented view again. That is how
a page change reaches the documentation.

Capture against a throw-away Hermes home holding one empty alias map and a
minimal weights file, never against a real install: the screenshots are
published, and a profile description or a private profile name would be too. The
full recipe is in `docs/user/README.md`.

Driving the page needs a browser: Chromium is required (no other dependency).
"""
import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/'docs'/'user'/'img'
sys.path.insert(0, str(ROOT/'src'))
BRIDGE = """<script>addEventListener('message', async e => {
  if(e.data.type !== 'roster:call') return;
  const r = await fetch('/call', {method: 'POST', body: JSON.stringify(e.data)});
  postMessage({type: 'roster:reply', id: e.data.id, ...await r.json()}, '*');
})</script>"""
READY = ("document.querySelectorAll('#pinc .inc').length > 0 || (() => {"
         "const e = document.querySelector('#onbkey'); return !!e && !e.hidden})()")
SETTLE = "document.fonts.ready.then(() => new Promise(r => setTimeout(r, 400)))"


def host_page():
    """Serves the page on a free local port as the Hermes tab would: a page without a frame is its own parent, so BRIDGE hears its calls and passes them to `Api.handle`. Returns the URL."""
    from hermes_roster import store
    from hermes_roster.api import Api
    api = Api(store.default_weights())

    class Handler(BaseHTTPRequestHandler):
        def reply(self, ctype, data):
            self.send_response(200); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(data))); self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.reply('text/html; charset=utf-8', (ROOT/'src/hermes_roster/roster.html').read_text(encoding='utf-8').replace('<head>', '<head>' + BRIDGE, 1).encode())

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            status, body = api.handle(req['method'], req['path'], req.get('body'))
            self.reply('application/json', json.dumps({'status': status, 'body': body}).encode())

        def log_message(self, *a): pass
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{httpd.server_address[1]}/'


class Browser:
    """A headless Chromium page, driven over the DevTools protocol (websocket, standard library only)."""

    def __init__(self, url, size, exe='chromium'):
        self.port = self._free_port()
        self.profile = tempfile.mkdtemp(prefix='roster-shots-')
        self.proc = subprocess.Popen(
            [exe, '--headless=new', '--disable-gpu', '--no-sandbox',
             '--hide-scrollbars', f'--remote-debugging-port={self.port}', f'--user-data-dir={self.profile}',
             f'--window-size={size[0]},{size[1]}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.ws = WS(self._target())
        self.call('Page.enable')
        self.call('Emulation.setDeviceMetricsOverride', width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
        self.navigate(url)

    @staticmethod
    def _free_port():
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            return s.getsockname()[1]

    def _target(self):
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen(f'http://127.0.0.1:{self.port}/json', timeout=2))
                pages = [t for t in tabs if t['type'] == 'page']
                if pages:
                    return pages[0]['webSocketDebuggerUrl']
            except OSError:
                pass
            time.sleep(0.2)
        raise SystemExit('chromium did not open its devtools port')

    def call(self, method, **params):
        return self.ws.recv(self.ws.send(method, **params)).get('result', {})

    def js(self, body):
        r = self.call('Runtime.evaluate', expression=f'(() => {{ {body} }})()', returnByValue=True, awaitPromise=True)
        return r.get('result', {}).get('value')

    def navigate(self, url):
        self.call('Page.navigate', url=url)
        for _ in range(150):
            if self.js('return document.readyState') == 'complete' and self.js(f'return !!({READY})'):
                self.js(f'return {SETTLE}')
                return
            time.sleep(0.2)
        raise SystemExit(f'the page at {url} never became ready')

    def shot(self, path, box=None, pad=0):
        clip = None
        if box:
            rect = self.js(box)
            if not rect:
                raise SystemExit(f'cannot measure {box}')
            clip = {'x': round(rect['x'] - pad, 2), 'y': round(rect['y'] - pad, 2),
                    'width': round(rect['width'] + 2 * pad, 2), 'height': round(rect['height'] + 2 * pad, 2), 'scale': 1}
        data = self.call('Page.captureScreenshot', format='png', captureBeyondViewport=bool(clip), **({'clip': clip} if clip else {}))['data']
        Path(path).write_bytes(base64.b64decode(data))
        print(f'  {Path(path).name}: {Path(path).stat().st_size // 1024} kB')
        return path

    def close(self):
        try:
            self.ws.close()
        finally:
            self.proc.kill()
            self.proc.wait()
            shutil.rmtree(self.profile, ignore_errors=True)


class WS:
    """A minimal websocket client: the handshake plus the two frames this script sends."""

    def __init__(self, url):
        _, rest = url.split('://', 1)
        hostport, path = rest.split('/', 1)
        host, port = hostport.split(':')
        self.s = socket.create_connection((host, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f'GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n'
                        f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            buf += self.s.recv(4096)
        if b' 101 ' not in buf.split(b'\r\n')[0]:
            raise SystemExit('devtools refused the websocket upgrade')
        self.rest = buf.split(b'\r\n\r\n', 1)[1]
        self.n = 0

    def send(self, method, **params):
        self.n += 1
        data = json.dumps({'id': self.n, 'method': method, 'params': params}).encode()
        header = bytearray([0x81])
        if len(data) < 126:
            header.append(0x80 | len(data))
        elif len(data) < 65536:
            header.append(0x80 | 126); header += struct.pack('>H', len(data))
        else:
            header.append(0x80 | 127); header += struct.pack('>Q', len(data))
        mask = os.urandom(4)
        self.s.sendall(bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        return self.n

    def _read(self, n):
        while len(self.rest) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise SystemExit('chromium closed the connection')
            self.rest += chunk
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def recv(self, want):
        while True:
            code, length = self._read(2)
            n = length & 0x7f
            if n == 126:
                n = struct.unpack('>H', self._read(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._read(8))[0]
            payload = self._read(n)
            if code & 0x0f == 8:
                raise SystemExit('chromium closed the websocket')
            message = json.loads(payload)
            if message.get('id') == want:
                return message

    def close(self):
        try:
            self.s.sendall(b'\x88\x82' + b'\0\0\0\0' + b'ab')
        except OSError:
            pass
        self.s.close()


BOX = ("const e = document.querySelector({sel}); if(!e) return null; const r = e.getBoundingClientRect();"
       "return {{x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height}}")


def box(selector):
    """The clip of one element, in page coordinates."""
    return BOX.format(sel=json.dumps(selector))


def union(*selectors):
    """The clip covering several elements, in page coordinates."""
    parts = ', '.join(json.dumps(s) for s in selectors)
    return ("const rs = [%s].map(s => document.querySelector(s)).filter(Boolean).map(e => e.getBoundingClientRect());"
            "if(!rs.length) return null;"
            "const x = Math.min(...rs.map(r => r.left)), y = Math.min(...rs.map(r => r.top));"
            "return {x: x + scrollX, y: y + scrollY,"
            "width: Math.max(...rs.map(r => r.right)) - x, height: Math.max(...rs.map(r => r.bottom)) - y}") % parts


CHART = union('#scatter', '#mapleg')

MODELS = ("const d = document.querySelector('#modsum').closest('details').getBoundingClientRect();"
          "return {x: d.left + scrollX, y: d.top + scrollY, width: d.width, height: d.height}")


def wait_for(b, condition, seconds=30):
    for _ in range(int(seconds * 5)):
        if b.js(condition):
            return
        time.sleep(0.2)
    raise SystemExit(f'timed out waiting for {condition}')


def open_models_table(b):
    b.js("document.querySelector('#methbox').open = true; document.querySelector('#modsum').parentElement.open = true;"
         "document.querySelector('#modsum').scrollIntoView(); return true")
    b.js(f'return {SETTLE}')


def capture(b, out, only=None):
    """Every screenshot the user documentation shows, in reading order."""
    steps = [
        ('onboarding', box('#onbkey'), None),
        ('dashboard', None, None),
        ('weights', box('#p-weights'), None),
        ('scatter', CHART, None),
        ('alias', box('#p-alias'), None),
        ('auxiliary', box('#p-aux'), None),
        ('apply', box('#appdlg'),
         lambda: b.js("document.querySelector('#save').click(); return true"),
         "return document.querySelector('#dlgst').textContent.indexOf('Computing') < 0"),
        ('autopilot', box('#apdlg'), lambda: b.js("document.querySelector('#apbtn').click(); return true")),
        ('footer', box('.foot'), lambda: b.js("document.querySelector('.foot').scrollIntoView(); return true")),
    ]
    for name, clip, action, *ready in steps:
        path = out/f'{name}.png'
        if only and name not in only:
            continue
        if name == 'onboarding' and b.js("const e = document.querySelector('#onbkey'); return !e || e.hidden"):
            print(f'  {name}.png: skipped, a key is set (point XDG_DATA_HOME at a folder without one)')
            continue
        if action:
            action()
            wait_for(b, ready[0] if ready else 'return true')
            b.js(f'return {SETTLE}')
        b.shot(path, clip)
        if name == 'apply':
            b.js("document.querySelector('#appdlg').close(); return true")
        if name == 'autopilot':
            b.js("document.querySelector('#apdlg').close(); return true")
    if only and 'models' not in only:
        return
    open_models_table(b)
    b.shot(out/'models.png', MODELS)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--browser', default=shutil.which('chromium') or shutil.which('chromium-browser'), help='Chromium, Chrome or Edge executable (default: chromium on the PATH)')
    ap.add_argument('--out', default=str(OUT), help=f'screenshot folder (default {OUT.relative_to(ROOT)})')
    ap.add_argument('--width', type=int, default=1440, help='viewport width, 1260 or more docks the weights panel')
    ap.add_argument('--height', type=int, default=1000)
    ap.add_argument('--only', default='', help='comma-separated shots to capture (default: all)')
    a = ap.parse_args()
    if not a.browser:
        sys.exit('chromium is needed to render the page (--browser)')
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f'capturing -> {out}')
    b = Browser(host_page(), (a.width, a.height), a.browser)
    try:
        capture(b, out, {s.strip() for s in a.only.split(',') if s.strip()} or None)
    finally:
        b.close()
    print('done')


if __name__ == '__main__':
    main()
