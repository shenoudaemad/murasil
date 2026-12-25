#!/usr/bin/env python3
"""murasil - run HTTP request files and check what came back.

    murasil run api.http                 run every request, check every assertion
    murasil run api.http --json          the same run, machine readable
    murasil run api.http --parallel      requests at once (no capture chaining)
    murasil run api.http --fail-fast     stop at the first failed assertion
    murasil run api.http --env base=http://localhost:8099

A request file is the `.http` format VS Code and JetBrains use, with three
directives added for checking results:

    ###
    # @name health
    # @assert status == 200
    # @assert time < 500
    GET {{base}}/health

    ###
    # @name login
    # @capture token = json.token
    # @assert json.token exists
    POST {{base}}/login
    Content-Type: application/json

    {"user": "shenouda"}

Assertions: status == 200 / status < 400, time < 500, body contains "text",
header content-type contains "json", json.<path> exists, json.<path> == value,
json.<path> length == 3.

Standard library only. Nothing is written anywhere except stdout.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import client
import httpfile


class Result:
    def __init__(self, request, response):
        self.request = request
        self.response = response
        self.checks = []          # (expression, ok, detail)
        self.captured = {}

    @property
    def ok(self):
        return self.response.ok() and all(ok for _, ok, _ in self.checks)

    def as_dict(self):
        return {
            "name": self.request.name or "%s %s" % (self.request.method, self.request.url),
            "method": self.request.method,
            "url": self.request.url,
            "status": self.response.status,
            "time_ms": round(self.response.elapsed_ms, 2),
            "bytes": len(self.response.body),
            "error": self.response.error,
            "ok": self.ok,
            "checks": [{"assert": expr, "ok": ok, "detail": detail} for expr, ok, detail in self.checks],
            "captured": self.captured,
        }


def check(expression, response):
    """Evaluate one assertion against a response. Returns (ok, detail)."""
    expression = expression.strip()
    payload = httpfile.as_json(response.text)

    if expression.startswith("status"):
        operator, value = _comparison(expression[len("status"):])
        actual = response.status
        return _compare(actual, operator, int(value)), "status is %s" % actual

    if expression.startswith("time"):
        operator, value = _comparison(expression[len("time"):])
        return _compare(response.elapsed_ms, operator, float(value)), "took %.1f ms" % response.elapsed_ms

    if expression.startswith("body contains"):
        needle = expression[len("body contains"):].strip().strip('"')
        return needle in response.text, "body %s contain %r" % ("does" if needle in response.text else "does not", needle)

    if expression.startswith("header "):
        rest = expression[len("header "):].strip()
        name, _, tail = rest.partition(" ")
        value = response.header(name)
        if value is None:
            return False, "no %s header" % name
        if tail.strip().startswith("contains"):
            needle = tail.strip()[len("contains"):].strip().strip('"')
            return needle in value, "%s: %s" % (name, value)
        if tail.strip().startswith("=="):
            wanted = tail.strip()[2:].strip().strip('"')
            return value == wanted, "%s: %s" % (name, value)
        return True, "%s: %s" % (name, value)

    if expression.startswith("json."):
        body = expression[len("json."):]
        if body.endswith(" exists"):
            path = body[:-len(" exists")].strip()
            value = httpfile.json_path(payload, path)
            return value is not None, "json.%s is %r" % (path, value)
        if " length " in body:
            path, _, wanted = body.partition(" length ")
            value = httpfile.json_path(payload, path.strip())
            operator, number = _comparison(" " + wanted.strip())
            try:
                length = len(value)
            except TypeError:
                return False, "json.%s has no length" % path.strip()
            return _compare(length, operator, int(number)), "json.%s length is %d" % (path.strip(), length)
        for operator in ("==", "!="):
            if operator in body:
                path, _, wanted = body.partition(operator)
                value = httpfile.json_path(payload, path.strip())
                wanted = wanted.strip().strip('"')
                if isinstance(value, bool):
                    wanted_value = wanted.lower() == "true"
                elif isinstance(value, (int, float)):
                    try:
                        wanted_value = float(wanted)
                    except ValueError:
                        wanted_value = wanted
                else:
                    wanted_value = wanted
                same = value == wanted_value
                return (same if operator == "==" else not same), "json.%s is %r" % (path.strip(), value)

    return False, "unknown assertion %r" % expression


def _comparison(text):
    text = text.strip()
    for operator in ("==", "!=", "<=", ">=", "<", ">"):
        if text.startswith(operator):
            return operator, text[len(operator):].strip()
    return "==", text


def _compare(actual, operator, wanted):
    if operator == "==":
        return actual == wanted
    if operator == "!=":
        return actual != wanted
    if operator == "<":
        return actual < wanted
    if operator == ">":
        return actual > wanted
    if operator == "<=":
        return actual <= wanted
    if operator == ">=":
        return actual >= wanted
    return False


def apply_captures(result):
    """Pull values out of a response into the variable table for later requests."""
    for directive in result.request.captures:
        name, _, source = directive.partition("=")
        name, source = name.strip(), source.strip()
        if source.startswith("json."):
            value = httpfile.json_path(httpfile.as_json(result.response.text), source[len("json."):])
        elif source.startswith("header "):
            value = result.response.header(source[len("header "):].strip())
        elif source == "body":
            value = result.response.text
        else:
            value = None
        if value is not None:
            result.captured[name] = value


def run_file(path, variables, parallel=False, fail_fast=False, timeout=30.0):
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    file_variables, requests = httpfile.parse(text, variables)
    variables = file_variables
    results = []

    if parallel:
        def one(request):
            response = client.send(request.method, request.url, request.headers, request.body, timeout)
            result = Result(request, response)
            for expression in request.asserts:
                ok, detail = check(expression, response)
                result.checks.append((expression, ok, detail))
            return result

        with ThreadPoolExecutor(max_workers=min(8, max(1, len(requests)))) as pool:
            results = list(pool.map(one, requests))
        return results

    for request in requests:
        # variables captured by an earlier request are substituted here
        request.url = httpfile.substitute(request.url, variables)
        request.headers = {k: httpfile.substitute(v, variables) for k, v in request.headers.items()}
        if request.body:
            request.body = httpfile.substitute(request.body, variables)
        response = client.send(request.method, request.url, request.headers, request.body, timeout)
        result = Result(request, response)
        for expression in request.asserts:
            ok, detail = check(expression, response)
            result.checks.append((expression, ok, detail))
        apply_captures(result)
        variables.update(result.captured)
        results.append(result)
        if fail_fast and not result.ok:
            break
    return results


def print_human(results, colour=True):
    def paint(text, code):
        return "\x1b[%sm%s\x1b[0m" % (code, text) if colour else text

    failures = 0
    for result in results:
        response = result.response
        name = result.request.name or "%s %s" % (result.request.method, result.request.url)
        status = response.status if response.error is None else "ERR"
        mark = paint("ok  ", "32") if result.ok else paint("FAIL", "31")
        print("%s %-28s %s %-16s %6.1f ms  %6d B" % (
            mark, name, result.request.method, status, response.elapsed_ms, len(response.body)))
        if response.error:
            print("       %s" % paint(response.error, "31"))
        for expression, ok, detail in result.checks:
            if not ok:
                failures += 1
                print("       %s %s (%s)" % (paint("assert failed:", "31"), expression, detail))
        for key, value in result.captured.items():
            print("       captured %s = %r" % (key, value))
    total = len(results)
    passed = sum(1 for r in results if r.ok)
    print()
    summary = "%d/%d requests ok" % (passed, total)
    print(paint(summary, "32" if passed == total else "31"))
    return 0 if passed == total else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="murasil", description="run HTTP request files and check the answers")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run a .http file")
    run.add_argument("file")
    run.add_argument("--env", action="append", default=[], metavar="NAME=VALUE")
    run.add_argument("--parallel", action="store_true", help="send requests at once (no capture chaining)")
    run.add_argument("--fail-fast", action="store_true")
    run.add_argument("--json", action="store_true", help="machine readable output")
    run.add_argument("--timeout", type=float, default=30.0)
    run.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)

    variables = {}
    for item in args.env:
        if "=" not in item:
            print("--env wants NAME=VALUE, got %r" % item, file=sys.stderr)
            return 2
        key, value = item.split("=", 1)
        variables[key.strip()] = value.strip()

    if args.cmd == "run":
        results = run_file(args.file, variables, args.parallel, args.fail_fast, args.timeout)
        if args.json:
            payload = {
                "file": args.file,
                "ok": all(r.ok for r in results),
                "results": [r.as_dict() for r in results],
            }
            print(json.dumps(payload, indent=1))
            return 0 if payload["ok"] else 1
        return print_human(results, not args.no_color and sys.stdout.isatty())
    return 2


if __name__ == "__main__":
    sys.exit(main())
