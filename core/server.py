"""Transports for the engine.

stdio: one JSON-RPC message per line in and out; events go out as notifications
       {"jsonrpc":"2.0","method":"event","params":{"event":..., "data":...}}. Orchestra uses this.
http:  127.0.0.1 only. POST /rpc (a JSON-RPC request), GET /events (server-sent events),
       GET /files/<path> (files inside the open project, for playing takes and outputs).
"""
import json
import mimetypes
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from core.engine import Engine, dumps, handle


def serve_stdio(project=None):
    out_lock = threading.Lock()

    def send(obj):
        with out_lock:
            sys.stdout.write(dumps(obj) + '\n')
            sys.stdout.flush()

    engine = Engine(emit=lambda event, data: send(dict(jsonrpc='2.0', method='event', params=dict(event=event, data=data))))
    if project:
        engine.call('session.open', dict(path=project))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send(dict(jsonrpc='2.0', id=None, error=dict(code=-32700, message='parse error')))
            continue
        reply = handle(engine, msg)
        if reply is not None:
            send(reply)


class _Hub:
    """Fans engine events out to every open /events stream."""
    def __init__(self):
        self.subs, self.lock = [], threading.Lock()

    def emit(self, event, data):
        with self.lock:
            for q in self.subs:
                q.put((event, data))

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            self.subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.subs.remove(q)


def make_http_server(port=0, project=None):
    hub = _Hub()
    engine = Engine(emit=hub.emit)
    if project:
        engine.call('session.open', dict(path=project))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype='application/json'):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if urlparse(self.path).path != '/rpc':
                return self._send(404, '{}')
            n = int(self.headers.get('Content-Length', 0))
            try:
                msg = json.loads(self.rfile.read(n) or b'null')
            except json.JSONDecodeError:
                return self._send(200, dumps(dict(jsonrpc='2.0', id=None, error=dict(code=-32700, message='parse error'))))
            if not isinstance(msg, dict):
                return self._send(200, dumps(dict(jsonrpc='2.0', id=None, error=dict(code=-32600, message='invalid request'))))
            reply = handle(engine, msg)
            self._send(200, dumps(reply) if reply else '{}')

        def do_GET(self):
            path = urlparse(self.path).path
            if path == '/events':
                return self._events()
            if path.startswith('/files/'):
                return self._file(unquote(path[len('/files/'):]))
            self._send(404, '{}')

        def _events(self):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            q = hub.subscribe()
            try:
                self.wfile.write(b': connected\n\n')
                self.wfile.flush()
                while True:
                    try:
                        event, data = q.get(timeout=15)
                        self.wfile.write(f'event: {event}\ndata: {dumps(data)}\n\n'.encode())
                    except queue.Empty:
                        self.wfile.write(b': keepalive\n\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                hub.unsubscribe(q)

        def _file(self, rel):
            if engine.root is None:
                return self._send(404, '{}')
            root = Path(engine.root).resolve()
            f = (root / rel).resolve()
            if root not in f.parents or not f.is_file():  # nothing outside the project
                return self._send(404, '{}')
            self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or 'application/octet-stream')

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    return server, engine


def serve_http(port, project=None):
    server, _ = make_http_server(port, project)
    print(f'audio engine on http://127.0.0.1:{server.server_address[1]}', flush=True)
    server.serve_forever()
