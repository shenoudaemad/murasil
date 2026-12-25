# Changelog

## v1.0.0 - 2026-12-25

First release.

- Reads `.http` request files (the VS Code / JetBrains format): variables
  (`@base = ...`), `{{var}}` substitution, `###` separators, named requests.
- Runs the requests in order and checks results with in-file assertions:
  `status`, `time`, `body contains`, `header ... contains`, `json.<path>` value,
  existence and `length`.
- Captures values from one response into the next request
  (`# @capture token = json.token`, `# @capture id = header x-id`, `body`).
- `--parallel` sends the file's requests at once, `--fail-fast` stops at the
  first failure, `--json` prints a machine-readable run for CI, and the exit
  code is 1 when anything failed.
- `testserver.py` ships with the repo so the demo file runs with no setup.
- `verify.py` compares against curl (status and body bytes), checks the
  assertion engine against a suite with known answers, proves the capture chain
  with a server that answers 401 without the token, and measures parallel
  against sequential on a server that sleeps 100 ms per request.
- Standard library only: no requests, no HTTP client package.
