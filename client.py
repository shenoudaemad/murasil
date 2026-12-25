"""client.py - send one request with the standard library and time it.

Nothing here retries, follows redirects quietly, or hides a failure: whatever
the server answered is what the caller gets, including the raw bytes of the
body, so a response can be compared with curl's byte for byte.
"""

import http.client
import socket
import ssl
import time
from urllib.parse import urlsplit


class Response:
    def __init__(self, status, reason, headers, body, elapsed_ms, error=None):
        self.status = status
        self.reason = reason
        self.headers = headers          # list of (name, value), in wire order
        self.body = body                # bytes
        self.elapsed_ms = elapsed_ms
        self.error = error

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    def header(self, name):
        for key, value in self.headers:
            if key.lower() == name.lower():
                return value
        return None

    def ok(self):
        return self.error is None and 200 <= self.status < 400


def send(method, url, headers=None, body=None, timeout=30.0):
    """Send one request. A connection error comes back as a Response with .error set."""
    headers = dict(headers or {})
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return Response(0, "bad url", [], b"", 0.0,
                        error="only http and https are supported, got %r" % url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    payload = body.encode("utf-8") if isinstance(body, str) else body

    connection_class = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = connection_class(host, port, timeout=timeout)
    if parts.scheme == "https":
        connection.context = ssl.create_default_context()
    if payload is not None and not any(k.lower() == "content-length" for k in headers):
        headers["Content-Length"] = str(len(payload))
    headers.setdefault("Connection", "close")

    started = time.perf_counter()
    try:
        connection.request(method, path, body=payload, headers=headers)
        raw = connection.getresponse()
        data = raw.read()
        elapsed = (time.perf_counter() - started) * 1000.0
        return Response(raw.status, raw.reason, raw.getheaders(), data, elapsed)
    except (socket.timeout, ConnectionError, OSError, ssl.SSLError, http.client.HTTPException) as exc:
        elapsed = (time.perf_counter() - started) * 1000.0
        return Response(0, "error", [], b"", elapsed, error="%s: %s" % (type(exc).__name__, exc))
    finally:
        try:
            connection.close()
        except Exception:
            pass
