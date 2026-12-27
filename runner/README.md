# The runner

`./poly <command>` is a small Python script that calls this package. Python 3.9+, the standard library only. It starts containers,
runs the tests and keeps state in `~/.poly/projects/<id>/` (the state directory abbreviated below as `.poly/`); the heavy work is done by tools in containers (`tools/`, Hurl, k6).

## Something went wrong

1. **Read the message.** An error that you can act on is a sentence and an exit code 1. If it says *a bug of the runner*, it is one:
   the traceback is in the log.
2. **Read the log**, `.poly/log/poly.log`. It is always written: the command line, every external command with its exit code and time,
   the last lines of what a failed command has said, and everything that was on the screen. One run starts with `=== ./poly ...` and
   ends with `=== exit N`. To see it live: `./poly --debug <command>` or `POLY_DEBUG=1`.
3. **Run the failing command yourself.** A line `$ docker ...` in the log can be pasted into a shell as it is.
4. **Look at the state.** All of it is text in `.poly/`, see below. `./poly doctor` checks the machine, `./poly status` the services.

```
2026-12-16 04:09:54,873 3019753 DEBUG   poly.shell: $ docker kill -s KILL testsaregreen-app-1
                        process         module      what
```

| In `.poly/` | What | Written by |
|---|---|---|
| `state` | current lab, last and best scores, working file metadata digest, hints shown | `state.py` |
| `checks/<lab>/<timestamp>.json` | one attempt, its start time, status, score and optional `step`, `reason`, `summary` and `test` location | `poly check` and `poly watch` |
| `data/<theme>/<scale>-<seed>/` | a generated dataset; `manifest.json` is written last | `poly data` |
| `import/<dataset>-<engine>.json` | what is imported: T0, the fingerprint, progress, the volume it is in, `touched` by a load or tests | `poly import` |
| `snapshots/<name>/` | archives of volumes, the state of the import; `meta` is written last | `poly snapshot` |
| `snapshot-restored-<engine>` | exists while the DB is exactly what a snapshot has restored | `poly snapshot restore` |
| `runs/<lab>/<time>/` | a load run: `meta.json`, `k6-*`, `db.json`, `docker.csv`, the report | `poly load` |
| `app-build.log` | the last build of an incident's service | `incident.py` |
| `state.lock` | empty; two commands never change `state` or an import at the same time | `state.py` |
| `log/poly.log` | the log; the one before it is `poly.log.1` | `log.py` |

A check can be `incomplete`, `interrupted`, `error`, `blocked`, `failed` or `passed`. Only the last two
carry a score. A missing application before the first step blocks the attempt. Losing it after a successful
step fails the next step. A build error has its own reason and leaves the previous best intact.
`feedback.py` extracts failing assertions from Hurl's JSON report. The history stores short summaries
and source locations. Full request traces can contain application data, so review verbose output and
logs before sharing them.

`measurements.py` reads explicit Hurl duration assertions, page budgets, delivery deadlines and k6
summaries. A check script can append a `poly-measures ` line followed by a JSON array of
`[name, value, unit, operator, limit]` rows to its summary. Use the same limits as the k6 thresholds.
The exit code and the existing assertions still decide the result. The optional `measurements` field
in the attempt file stores values by step and a fingerprint for comparing consecutive attempts.

## The modules

From the top to the bottom; a module uses only those below it, or beside it.

| | |
|---|---|
| `cli.py`, `help.txt` | the words of the command line and which function they call; how every error ends |
| `commands/` | one module per group of commands: what the user sees, in which order things happen |
| &nbsp;&nbsp;`start` `infra` `environment` | start, stop, status; db, cache, queue, mock, monitor; doctor, setup, uninstall |
| &nbsp;&nbsp;`lab` `check` `watch` | labs, solve, hint, lint; check, test, seed; watch |
| &nbsp;&nbsp;`app` | reproduce, app: the incidents |
| &nbsp;&nbsp;`history` `snapshot` `load` | stage 2: data, import, verify; snapshot; load, report |
| `testing.py` | runs the tests of a step: sequences, races, kills, loads |
| `incident.py` | the service of an incident: build, deploy, kill, load |
| `monitoring.py` | Prometheus, Grafana, the exporter that follows the DB |
| `runs.py` | the folders of the load runs, and the report |
| `workspace.py`, `commands/projects.py` | working copies, local state, port allocation and Docker namespaces |
| `state.py` | what is remembered between commands |
| `engines.py` | what differs between PostgreSQL, MySQL and MongoDB |
| `k6.py`, `volumes.py` | the load generator with its limits; volumes to archives and back |
| `labs.py` | the labs, the strict reader of `lab.yaml`, the groups of tests |
| `services.py` | the services: ports, addresses, start and stop |
| `docker.py`, `net.py` | command lines for Docker; does a port answer |
| `shell.py` | **the only door to other programs** |
| `console.py`, `log.py`, `config.py`, `errors.py` | messages, the log, paths and settings, the errors |

`./poly check`, for example: `cli.main` → `commands/check.py: check` → for each step `testing.run_step` → `docker.tool` makes the
command line of a Hurl container → `shell.run` runs and logs it → `check.readable` cuts the output down to the errors.

## Rules

- **Programs** start only through `shell.run` (the output comes back) and `shell.attached` (on the terminal). Never `subprocess`.
- **Errors**: `raise PolyError("what is wrong: what to do")` for whatever the user can act on. Do not catch what you do not expect:
  it has to reach `cli.main` and the log.
- **Cleanup** is a `finally`. Ctrl+C is a `KeyboardInterrupt`; SIGTERM and SIGHUP (a closed terminal) are turned into one: all run it.
  It must not raise for small things, or it hides the first error. What must not stop halfway goes into `shell.uninterrupted()`.
- **Containers of tools** are made by `docker.tool`, with a memory limit if they can grow. A load is always capped (`k6.py`).
- **Data**: a command that replaces it checks everything first and changes last (`commands/snapshot.py`).
- **Files in `.poly/`** are written whole (`state.write_whole`); what marks them complete is written last.
- Settings are read as `config.settings.x` and paths as `config.POLY_DIR`, not imported by name: the tests replace them.

## To add something

- **A command**: a function in `commands/`, a line in `cli.py`, a line in `help.txt`, a row in `COMMANDS` of `tests/test_cli.py`
  (a test fails if the help misses it).
- **A service**: `infra/compose.yml` (a profile of the same name) and a row in `services.ALL`. An engine also needs a class in `engines.py`.
- **A field of lab.yaml**: `LAB_FIELDS` or `STEP_FIELDS` in `labs.py`; the format is described in `tracks/social/01-profiles/lab.yaml`.
- **A moment for the tests** (`{{ago_23h}}`): `MOMENTS` in `testing.py`.

## Tests

```bash
python3 -m unittest discover tests                  # all, from the root of the repo; about 15 s
python3 -m unittest discover tests -k restore        # only the tests with this word in the name
```

`tests/smoke.sh` runs all three engines and checks where each starter fails. `tests/isolation.sh`
checks two independent projects. `python3 tests/release.py` applies the walkthrough SQL to a disposable
copy of incident 04 and requires all steps to pass. It then hides an earlier comment and requires the
rollout check to identify the missing write. These checks run in GitHub Actions alongside the unit tests.

An incident with `production:` in `lab.yaml` is a release: copy 1 runs that folder, copy 2 the learner's code, on one database. `@rollout` in the `tests:`
of a step starts both on a fresh copy of the data, `@load` does it while people and an analyst use the database (the last section of `incident.py`).

A step of an incident may limit its work: `reads: 10000` in `lab.yaml` is the pages of the database that one request may read on average. It is
counted by `pg_stat_statements`, so it is the same on every machine; a limit in milliseconds is not.

Docker is replaced by a fake at the only door (`tests/support.py: FakeShell`): a test says what a command answers and looks at what
was run and in which order. The volume copies and `shell.py` are tested with real programs; without Docker the first are skipped.

| | |
|---|---|
| `test_basics.py` | settings, the log, starting programs, the state |
| `test_labs.py` | `lab.yaml`, the groups of tests, the real labs are in order |
| `test_cli.py` | every command line, every way a command can end |
| `test_check.py` | steps, watch, incidents, services |
| `test_stage2.py` | import, snapshots, load, uninstall: failures and Ctrl+C included |
| `test_checkers.py` | the tools: `verify`, the comparison of reports, the push mock |
