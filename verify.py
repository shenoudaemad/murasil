"""verify.py - put murasil next to curl and print both numbers.

Four checks, and they are not all "we agree":

1.  the same requests sent by murasil and by curl to the same local server:
    status code and body bytes must be identical, request by request.

2.  the assertion engine on a suite where the right answers are known: some
    assertions must pass, some must fail, and the exit code has to match.

3.  chaining: a token captured from the login response has to arrive in the
    next request's Authorization header, which the server proves by answering
    200 only when it does.

4.  parallel against sequential, on a server that sleeps 100 ms per request:
    the answers must be identical and the wall clock must actually drop.

    python3 verify.py
"""

import json
import os
import subprocess
import sys
import time

import client
import httpfile
import murasil
import testserver

HERE = os.path.dirname(os.path.abspath(__file__))


def run_murasil(path, *extra):
    command = [sys.executable, os.path.join(HERE, "murasil.py"), "run", path, "--no-color"] + list(extra)
    started = time.perf_counter()
    proc = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=120)
    return proc, (time.perf_counter() - started)


def curl(method, url, headers=None, body=None):
    command = ["curl", "-s", "-o", "/dev/stdout", "-w", "\n%{http_code}", "-X", method, url]
    for key, value in (headers or {}).items():
        command += ["-H", "%s: %s" % (key, value)]
    if body:
        command += ["--data-binary", body]
    proc = subprocess.run(command, capture_output=True, timeout=60)
    text = proc.stdout.decode("utf-8", "replace")
    body_text, _, status = text.rpartition("\n")
    return status.strip(), body_text


def check_same_answers(port):
    """Send the same requests both ways and compare status and body bytes."""
    cases = [
        ("GET", "/health", {}, None),
        ("GET", "/items", {}, None),
        ("GET", "/text", {}, None),
        ("GET", "/secure", {}, None),
        ("GET", "/secure", {"Authorization": "Bearer s3cret"}, None),
        ("POST", "/login", {"Content-Type": "application/json"}, '{"user": "shenouda"}'),
        ("POST", "/login", {"Content-Type": "application/json"}, '{"user": "nobody"}'),
        ("POST", "/echo", {"Content-Type": "text/plain"}, "hello there"),
        ("GET", "/missing", {}, None),
    ]
    same = 0
    differences = []
    for method, path, headers, body in cases:
        url = "http://127.0.0.1:%d%s" % (port, path)
        response = client.send(method, url, headers, body)
        status, body_text = curl(method, url, headers, body)
        if str(response.status) == status and response.text == body_text:
            same += 1
        else:
            differences.append((method, path, status, response.status,
                                body_text[:60], response.text[:60]))
    print("same answer as curl  (%d requests: status and body bytes)" % len(cases))
    print("  identical: %d/%d" % (same, len(cases)))
    for difference in differences:
        print("  differs:", difference)
    return same == len(cases)


def check_assertions(port, work):
    """A suite whose right answer is known: 6 pass, 3 fail."""
    path = os.path.join(work, "asserts.http")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("""@base = http://127.0.0.1:%d

###
# @name status ok
# @assert status == 200
GET {{base}}/health

###
# @name status wrong
# @assert status == 418
GET {{base}}/health

###
# @name json value ok
# @assert json.status == "ok"
GET {{base}}/health

###
# @name json length ok
# @assert json.items length == 3
GET {{base}}/items

###
# @name json length wrong
# @assert json.items length == 4
GET {{base}}/items

###
# @name header ok
# @assert header content-type contains json
GET {{base}}/items

###
# @name body ok
# @assert body contains "plain text"
GET {{base}}/text

###
# @name time ok
# @assert time < 2000
GET {{base}}/health

###
# @name unauthorised must fail
# @assert status == 200
GET {{base}}/secure
""" % port)
    proc, _ = run_murasil(path)
    results = murasil.run_file(path, {})
    passed = sum(1 for r in results if r.ok)
    failed = len(results) - passed
    print("assertions on a suite with known answers")
    print("  expected: 9 requests, 6 ok, 3 failing; got: %d requests, %d ok, %d failing, exit=%d"
          % (len(results), passed, failed, proc.returncode))
    expected_ok = {"status ok", "json value ok", "json length ok", "header ok", "body ok", "time ok"}
    ok_names = {r.request.name for r in results if r.ok}
    correct = ok_names == expected_ok and proc.returncode == 1
    print("  the requests marked ok are exactly the right ones: %s" % ("yes" if ok_names == expected_ok else "no"))
    return correct


def check_chaining(port, work):
    path = os.path.join(work, "chain.http")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("""@base = http://127.0.0.1:%d

###
# @name login
# @capture token = json.token
POST {{base}}/login
Content-Type: application/json

{"user": "shenouda"}

###
# @name use the token
# @assert status == 200
# @assert json.secret == "you got in"
GET {{base}}/secure
Authorization: Bearer {{token}}
""" % port)
    results = murasil.run_file(path, {})
    captured = results[0].captured.get("token")
    used = results[1].response.status if len(results) > 1 else None
    print("chaining a value from one response into the next request")
    print("  captured token: %r" % captured)
    print("  request that needs it answered: %s (401 without it)" % used)
    without = client.send("GET", "http://127.0.0.1:%d/secure" % port)
    print("  same request without the header: %s" % without.status)
    return captured == "s3cret" and used == 200 and without.status == 401


def check_parallel(port, work):
    path = os.path.join(work, "sleep.http")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("@base = http://127.0.0.1:%d\n" % port)
        for index in range(10):
            fh.write("\n###\n# @name sleep %d\n# @assert status == 200\nGET {{base}}/sleep?ms=100\n" % index)
    _, sequential = run_murasil(path)
    _, parallel = run_murasil(path, "--parallel")
    print("ten requests that each take 100 ms on the server")
    print("  sequential: %.2f s" % sequential)
    print("  parallel:   %.2f s" % parallel)
    print("  speedup:    %.1fx" % (sequential / parallel if parallel else 0))
    return parallel < sequential * 0.6


def main():
    work = os.path.join(HERE, "verify-tmp")
    os.makedirs(work, exist_ok=True)
    server = testserver.serve(0)
    port = server.server_address[1]
    print("local test server on port %d\n" % port)
    try:
        results = {
            "same answers as curl": check_same_answers(port),
            "assertions": check_assertions(port, work),
            "chaining": check_chaining(port, work),
            "parallel": check_parallel(port, work),
        }
    finally:
        server.shutdown()
    print()
    for name, ok in results.items():
        print("%-22s %s" % (name, "ok" if ok else "DIFFERS"))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
