"""testserver.py - a small local server the verification runs against.

It answers the same way every time, so a response can be compared byte for
byte between murasil and curl, and it can be told to sleep so timing is
measurable.
"""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, payload, content_type="application/json", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            return self._send(200, {"status": "ok", "uptime": 42})
        if parsed.path == "/sleep":
            ms = int(parse_qs(parsed.query).get("ms", ["100"])[0])
            time.sleep(ms / 1000.0)
            return self._send(200, {"slept_ms": ms})
        if parsed.path == "/items":
            return self._send(200, {"items": [{"id": 1}, {"id": 2}, {"id": 3}]})
        if parsed.path == "/secure":
            token = self.headers.get("Authorization")
            if token != "Bearer s3cret":
                return self._send(401, {"error": "no token"})
            return self._send(200, {"secret": "you got in"})
        if parsed.path == "/text":
            return self._send(200, b"plain text body\n", content_type="text/plain")
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if parsed.path == "/login":
            try:
                payload = json.loads(raw or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad json"})
            if payload.get("user") == "shenouda":
                return self._send(200, {"token": "s3cret", "user": "shenouda"})
            return self._send(403, {"error": "unknown user"})
        if parsed.path == "/echo":
            return self._send(200, {"method": "POST", "length": len(raw), "body": raw.decode("utf-8", "replace")})
        return self._send(404, {"error": "not found"})


def serve(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8099
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("listening on http://127.0.0.1:%d" % server.server_port, flush=True)
    server.serve_forever()
