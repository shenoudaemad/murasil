"""httpfile.py - read .http request files.

The format is the one VS Code REST Client and JetBrains HTTP Client use, minus
the parts that need a GUI: requests separated by `###`, an optional request
name, method and URL on the first line, headers under it, a blank line, then a
body. Lines starting with `# @` are murasil directives (capture, assert), and
`@name = value` lines define variables.

    @base = http://127.0.0.1:8099

    ###
    # @name health
    # @assert status == 200
    # @assert time < 500
    GET {{base}}/health

    ###
    # @name login
    # @capture token = json.token
    POST {{base}}/login
    Content-Type: application/json

    {"user": "shenouda"}
"""

import json
import re

VARIABLE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
DIRECTIVE = re.compile(r"^#\s*@(\w+)\s*(.*)$")


class Request:
    def __init__(self, method, url, headers, body, name, asserts, captures, line):
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
        self.name = name
        self.asserts = asserts
        self.captures = captures
        self.line = line

    def __repr__(self):
        return "Request(%s %s)" % (self.method, self.url)


def parse(text, variables=None):
    """Turn the text of a .http file into (variables, requests)."""
    variables = dict(variables or {})
    requests = []
    block = []
    for line in text.splitlines():
        if line.strip() == "###":
            _flush(block, variables, requests)
            block = []
        else:
            block.append(line)
    _flush(block, variables, requests)
    return variables, requests


def _flush(lines, variables, requests):
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return

    name = None
    asserts = []
    captures = []
    head = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("@") and "=" in stripped and not stripped.startswith("@@"):
            key, value = stripped[1:].split("=", 1)
            variables[key.strip()] = substitute(value.strip(), variables)
            continue
        match = DIRECTIVE.match(stripped)
        if match:
            kind, rest = match.group(1), match.group(2).strip()
            if kind == "name":
                name = rest
            elif kind == "assert":
                asserts.append(rest)
            elif kind == "capture":
                captures.append(rest)
            continue
        head.append(line)

    if not head:
        return
    first = head[0].strip()
    parts = first.split(None, 1)
    if len(parts) == 2 and parts[0].upper() in (
            "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        method, url = parts[0].upper(), parts[1].strip()
    else:
        method, url = "GET", first
    url = substitute(url, variables)

    headers = {}
    body_lines = []
    in_body = False
    for line in head[1:]:
        if not in_body and not line.strip():
            in_body = True
            continue
        if in_body:
            body_lines.append(line)
        else:
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip()] = substitute(value.strip(), variables)
    body = "\n".join(body_lines).strip() or None
    if body:
        body = substitute(body, variables)
    requests.append(Request(method, url, headers, body, name, asserts, captures, 0))


def substitute(text, variables):
    def replace(match):
        key = match.group(1)
        if key in variables:
            return str(variables[key])
        return match.group(0)
    return VARIABLE.sub(replace, text)


def json_path(payload, path):
    """A tiny JSON path: dotted keys and [n] indexes."""
    node = payload
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            index = int(part[1:-1])
            if not isinstance(node, list) or index >= len(node):
                return None
            node = node[index]
        else:
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
    return node


def as_json(body):
    try:
        return json.loads(body)
    except (TypeError, ValueError):
        return None
