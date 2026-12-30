"""The page on a port of this machine, outside Hermes (`hermes roster serve`): it stands in for the Hermes tab, so the page and its API are the same."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 2_000_000
BRIDGE = """<script>addEventListener('message', async e => {
  if(e.source !== window) return;
  const m = e.data, reply = r => postMessage({type: 'roster:reply', id: m.id, ...r}, '*');
  try{
    if(m.type === 'roster:open') window.open(m.url, '_blank', 'noopener');
    else if(m.type === 'roster:copy') await navigator.clipboard.writeText(m.text).then(() => reply({status: 200, body: {}}));
    else if(m.type === 'roster:call') reply(await (await fetch('/call', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(m)})).json());
  }catch(err){ reply({status: 502, body: {error: 'Roster does not answer: ' + err.message}}); }
})</script>"""


class Server(ThreadingHTTPServer):
    """One thread per request, so none waits for another. A port already in use is an error, also on Windows, where address reuse would share it; a connection the browser drops prints nothing."""
    daemon_threads = True
    allow_reuse_address = sys.platform != 'win32'

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError): super().handle_error(request, client_address)


def server(api, port=0, lan=False):
    """The server of the page, not started (`port` 0: any free one). It has no sign-in: it listens on 127.0.0.1 and accepts that Host only, or with `lan` on every interface under any Host, open to whoever reaches the port. Other sites are refused either way: Origin must name the Host, a call must be JSON, and no page may frame it."""
    class Handler(BaseHTTPRequestHandler):
        def allowed(self):
            port = self.server.server_address[1]
            hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            host, origin = self.headers.get('Host'), self.headers.get('Origin')
            return (lan or host in hosts) and (origin is None or origin.split('://', 1)[-1] == host)

        def reply(self, ctype, data):
            self.send_response(200)
            for k, v in (('Content-Type', ctype), ('Content-Length', str(len(data))), ('Cache-Control', 'no-store'), ('X-Frame-Options', 'DENY')): self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.allowed(): return self.send_error(403)
            if self.path.split('?', 1)[0] != '/': return self.send_error(404)
            html = Path(__file__).with_name('roster.html').read_text(encoding='utf-8')
            self.reply('text/html; charset=utf-8', html.replace('<head>', '<head>' + BRIDGE, 1).encode())

        def do_POST(self):
            if not self.allowed(): return self.send_error(403)
            if self.path != '/call': return self.send_error(404)
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json': return self.send_error(415)
            try:
                size = int(self.headers.get('Content-Length') or 0)
                if not 0 <= size <= MAX_BODY: return self.send_error(413)
                req = json.loads(self.rfile.read(size))
                method, path, body = req['method'], req['path'], req.get('body')
            except (ValueError, KeyError, TypeError, AttributeError): return self.send_error(400)
            status, answer = api.handle(method, path, body)
            self.reply('application/json', json.dumps({'status': status, 'body': answer}).encode())

        def log_message(self, *a): pass
    return Server(('0.0.0.0' if lan else '127.0.0.1', port), Handler)
