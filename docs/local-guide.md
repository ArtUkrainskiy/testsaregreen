# Running Tests are green locally

[Pick a task](../README.md) · [Incident workflow](../tracks/incidents/) · [Build your own service](../tracks/social/) · [Ports](#ports-and-access)

## Setup

Install Git, Python 3.9+ and Docker with Compose v2.
Use WSL2 on Windows. The runner uses the Python standard library. Hurl, k6 and the databases run in containers.

```bash
git clone https://github.com/ArtUkrainskiy/testsaregreen.git
cd testsaregreen
./poly doctor            # check the environment
./poly labs              # show available tasks
./poly setup postgres    # optional, pre-pull images
```

`start` pulls missing images automatically. `setup` without arguments uses `POLY_DB`
(default `postgres`). `setup all` prepares every engine. A single clone can serve all your projects.
Run `./poly` in a terminal to choose a project and an action. Use `n` for a new project, or `q` to leave.
From the platform root, `./poly start` goes straight to the project picker. A new lab gets a sibling directory
with an independent Git repository. Change to the printed directory and open it in your IDE.
The local `./poly` symlink runs this clone's script. No global installation is needed.
If you move a working copy, run `./poly start --project /new/path` from the platform root.
This updates its registration and repairs older relative launchers. `./poly projects` warns about damaged
records. You can still read a healthy project's progress from its directory while you repair a different record.

To run `poly` in any folder, you can add an alias to your shell profile. For example, if the
platform is in `~/projects/testsaregreen`, use `alias poly='"$HOME/projects/testsaregreen/poly"'`.
A full path to the script also works, including from a subdirectory of your solution.

## Fix a running service

```bash
./poly start incidents/04
cd ../stopped-by-a-migration
./poly reproduce
```

The project contains the ticket in `README.md`, a copy of the API contract and your editable service.
Edit that copy. Run `./poly app logs 2 -f` to follow the new release or `./poly app shell`
to inspect PostgreSQL. `./poly check` builds and tests your changes. A failing step on the
original service is expected. `./poly hint` gives one clue at a time.

`./poly app diff` shows your changes. `./poly app reset` resets the incident data and keeps your code.
`./poly stop` stops the containers and keeps the data. See [the incident catalog](../tracks/incidents/).

## Build your own service

After [setup](#setup), run these commands from the repository root.

```bash
./poly start social/01 postgres
cd ../social
./poly db url
```

Choose any language and connect to the printed database URL. Start your service at
the address printed by `./poly app url` and return 200 for `GET /health`. See [profiles](../tracks/social/01-profiles/)
for the first contract. `mysql` and `mongo` are also available.

### Working through the contract

Each lab defines steps in `lab.yaml`. In profiles, the health check comes first, followed by reference data,
the interest tree and registration. Check each step as you go.

```bash
./poly check                         # which steps are green, what is broken, what to do next
```

```
social/01-profiles Profiles and registration · db postgres · service http://localhost:8080

  ✓ 1 health     The service is up          1 req
  ✓ 2 reference  Countries and languages    9 req
  ✗ 3 interests  The interest tree          ← you are here
  · 4 register   Registration and profile
  ...

Last 2/8 · best 2/8
Step 3 · The interest tree
Goal   At most 3 levels, path to the root, a move takes the subtree, cycles are a 422.

POST /interests
  $.path count    expected 3    got 2    (line 22)
Test   /path/to/testsaregreen/tracks/social/01-profiles/tests/stage1/12-interests.hurl:22
Rerun with details   ./poly check -v
```

Each run repeats earlier steps and stops at the first failure. The runner loads the required reference data
through your API before each step. For an HTTP assertion, open the file at the printed line to inspect
the setup and the exact condition. A parallel step shows one failing request and counts the remaining
assertions. `./poly check -v` executes the checks again with a full trace. A race can give different
results on the next run.

If the environment blocks the first step, Poly tells you what is missing and leaves the score unset.
If the service disappears after a step succeeds, that step still counts. Use `./poly progress` to see
the latest result, including numeric comparisons when available, without sending another request.

When a step has a limit, `./poly check` and `./poly progress` show the measured value and target.
For example, a feed query can return the right posts and still read too many database pages.
A counter check compares the count with the actual list. It has no latency score.

`4,500 → 1,300 pages/request` means the previous attempt read 4,500 pages per request and this one
read 1,300. Poly compares consecutive attempts in the same working copy when the lab tests, database
engine, runner limits and measurement match. For HTTP deadlines it compares the slowest timed request
only when the number of timed requests matches. Local timings vary with machine load.

`./poly watch` repeats checks on a service restart or code change. Press `r` to retry or `q` to quit.
`./poly start` remembers your lab. Pass a different lab to check it directly, for example `./poly check social/02`.

`./poly test social/01` runs all the contract tests at once. Save `./poly solve social/01` for the walkthrough
and interview questions after your attempt.

### Switch between projects

```bash
# From the platform clone
./poly start social --dir ../social-go --remote git@example.org:me/social-go.git
./poly start incidents/02 --dir ../counters
./poly projects
./poly progress --project counters
./poly status --project social-go
./poly stop --project counters
cd ../social-go
./poly start social/02
./poly check --all
```

Every command targets the nearest project in this working directory or an explicit `--project`
(path, unique folder name or local ID). Each terminal can work on its own project.
There is no global switch. The next Social stage shares this implementation's database and code.
Use a separate `--dir` for a different implementation or incident. Starting another project leaves
the first one running. Use `./poly stop` to free resources and `./poly start` to resume.

The optional `--remote` only sets `origin` for a new local Git repository. Poly never stages, commits or pushes.
To connect an existing application, run `poly init social` in its root using the alias or full path.
It writes `poly.toml` and a local `.poly/id`. Keep `poly.toml` with your code and exclude `.poly/` from Git.
New repositories already ignore the local ID and launcher. After cloning a solution, use the alias
or full path to run `poly start` once. The new working copy gets an independent environment.

### Pick up where you left off

In a working copy, `./poly` opens its action menu. Choose `g` for progress, `s` to start the services,
`c` to check your code or `p` to pick another project. Choose `x` to stop services and keep the volumes.
An incident also offers `r` to reproduce it and `h` for the next hint. Each selection applies to one command.
You can also run the commands directly. Use `./poly help` for the reference.

`./poly progress` reads local files, so you can review your work with Docker stopped. The step list
describes the latest attempt. The best result stays visible even after an error or an interrupted run.
The history shows the five most recent attempts in local time. Use `./poly progress social/02` to
review another lab in the same track without changing the active one.

Poly checks file names, modification times, permissions and sizes to flag edits since a check began.
It skips common dependency and build directories. This is a reminder to rerun the tests. It cannot
detect every change in a running service or its data.

`./poly status` also checks Docker and prints the actual connection addresses. For an incident,
`./poly db url` and `./poly db shell` point to the service's own database. Use `./poly app reset`
to restore the original incident data.

### What survives a restart

`poly projects` lists the current stage, best score and Docker status even if a project is stopped.
The state directory shown by `poly status` is `~/.poly/projects/<id>/`. It contains settings, hints,
check attempts, imports, reports, logs and snapshots. Set `POLY_HOME` to choose a different base.
Keep this directory and `.poly/id`. After renaming a working copy on the same filesystem, run
`poly start` from its new location to refresh the link. If you move the platform itself, recreate
the local launcher or use its new absolute path.

Each working copy has its own Docker network, containers and persistent database and queue volumes.
Cache and mock data are temporary. If a previously used database or queue volume disappears,
Poly stops before creating an empty replacement. Check your Docker context and backups first.
Use `./poly stop --wipe` only if you intend to delete all remaining volumes of that project.

Back up your code, state and database separately before deleting
a folder or Docker volume. Git alone cannot restore the database, measurements or uncommitted work.

### Existing shared installations

Original `solutions/`, `.env`, `.poly/` and `testsaregreen` volumes stay in place. Use
`./poly --legacy status` and `./poly --legacy start incidents/02` from the platform clone to access them.
Add `--legacy` to each old command. That mode still shares resources across labs. No previous database,
uncommitted code or progress is automatically copied into a new project.

## Monitoring

`./poly monitor up` starts Prometheus and Grafana with dashboards for the database and host.
`./poly monitor up --telemetry` also receives traces and logs from your instrumented service
through OpenTelemetry. See the [monitoring guide](../infra/monitoring/README.md).

## Commands

Commands that change the running database or depend on a consistent dataset take a per-project lock.
While an import runs, a second import, a reset or a check in this workspace will stop with a message.
Press `r` in `./poly watch` to retry after the import finishes.

```
./poly start <lab> [db]       start what the lab needs and show the task
./poly stop [--wipe]         stop this project, --wipe deletes its volumes
./poly status                what is running and how to connect
./poly progress [lab]        local check history and next step
./poly setup [service|all]   prepare the environment (images of the chosen services or all)
./poly doctor                check the environment
./poly uninstall             remove project Docker resources with confirmation
./poly db up|down|status|url|shell|reset|logs
./poly db container postgres  # print this project's running PostgreSQL container name
./poly db down --wipe        delete only the running DB's volume (including incident databases on PostgreSQL)
./poly cache|queue up|down|url|shell|reset
./poly mock up|down|url|logs|mode|reset   mocks of external systems (push gateway, search cluster)
./poly monitor up|down|status   optional: Prometheus, Grafana, dashboards; --telemetry: traces and logs of your service
./poly check [-v]            step by step: what is green, what is next
./poly check --all           this lab and all the labs before it: did anything break?
./poly import <lab>          send generated history to the import endpoints
./poly verify                check answers on imported data before and after load
./poly snapshot save         save the imported state
./poly snapshot restore      overwrite current data with the saved state
./poly load <lab>            raise traffic in steps with k6
./poly report --compare <run>  compare the latest run with an earlier one
./poly reproduce | app | hint   incidents: show the problem, the given service, the next hint
./poly watch                 the same, re-run on service restart or code change
./poly labs                  list of labs
./poly test <lab> [-v]       all contract tests at once
./poly seed <lab>            only load the reference data
./poly solve <lab> [--stage 2]   walkthrough
```

Something is wrong with the runner itself? `./poly --debug <command>` shows every command it runs; the same is always
written to `log/poly.log` in the project state directory. More: [runner/README.md](../runner/README.md).

`./poly help` is the full reference. For the shared legacy setup, see `.env.example`.

## How it is built

```
poly, runner/            the runner, in Python; how it works and how to debug it: runner/README.md
infra/compose.yml        PostgreSQL 17 / MySQL 8.4 / MongoDB 8.0 (replica set), equal CPU/RAM limits;
                         a cache, Valkey 8; a queue, Redpanda (Kafka API)
infra/db/*               configs: pg_stat_statements + auto_explain, slow log + performance_schema, profiler
infra/monitoring/        optional: Prometheus, Grafana and its dashboards, the OpenTelemetry collector
tools/mocks/push.py      a mock push gateway: records every call, fails on command (`poly mock mode`)
tools/mocks/search.py    a mock search cluster: versioned documents, fails on command
tests/                   tests of the polygon itself: python3 -m unittest discover tests
tools/seed.py            loads reference data through the lab's API (the schema is yours, the harness does not know it)
tracks/<theme>/<lab>/
  README.md              the task
  lab.yaml               steps: which tests and which reference data each one needs;
                         `requires:` what to start besides the DB; [files] in brackets run in parallel
                         @fanout checks all 60 feeds on one deadline; @scheduled:file checks the timestamps in Hurl's report
  contract/openapi.yaml  the contract
  fixtures/              reference data and seed.json for the social labs
  service/               starter code for an incident
  load/                  k6 scripts for incidents or stage 2, where available
  tests/stageN/*.hurl    contract tests (black box over HTTP)
  walkthrough.md         walkthrough by DB + interview questions
```

The social track checks your service over HTTP. In labs 02–04 you can also import history, run k6 and compare reports.
Restoring a snapshot checks project ports before replacing data, selects the restored database engine
for the next start and updates monitoring. With a running queue, save and restore the DB and queue together
before each comparable run. `report --compare` warns if either run lacks a matching pair.

`load` requires a recorded, completed import and checks its manifest before sampling keys. If the Docker
volume differs, Poly preserves the record and stops. Check your Docker context or restore the matching
snapshot. Seeds such as `01` and `1` identify the same dataset. Existing imports keep their original paths.

Generator version 6 records the change to #TAG media URLs. If you regenerated older files and the fingerprints
differ, restore the files used for the import or make a new import in a clean database. Keep a snapshot
before replacing data you need.

See the [posts experiment](../tracks/social/02-posts/) for the import contract and snapshot workflow.
Individual incidents can enforce deadlines, database page budgets and recovery after a crash.

## Ports and access

Poly picks and remembers free ports at creation. These are the preferred defaults.
To pin a port, set its environment variable before creating the project. Use `poly status`
and `poly monitor status` to see the actual addresses. Application-specific `.env` files stay separate.

| What | Preferred address | Environment variable |
|---|---|---|
| PostgreSQL | `127.0.0.1:15432` | `POLY_PG_PORT` |
| MySQL | `127.0.0.1:13306` | `POLY_MYSQL_PORT` |
| MongoDB | `127.0.0.1:17017` | `POLY_MONGO_PORT` |
| Valkey (Redis protocol) | `redis://127.0.0.1:16379` | `POLY_VALKEY_PORT` |
| Redpanda (Kafka protocol) | `127.0.0.1:19092` | `POLY_KAFKA_PORT` |
| Push gateway (mock) | `http://127.0.0.1:18090/push` | `POLY_PUSH_PORT` |
| Search cluster (mock) | `http://127.0.0.1:18091/docs` | `POLY_SEARCH_PORT` |
| Grafana, Prometheus, Jaeger, OTLP (optional) | `http://localhost:13000`, `:19090`, `:16686`, `:4318` | `POLY_GRAFANA_PORT`, … |
| second incident instance | `http://localhost:18082` | `POLY_APP2_PORT` |
| your service or first incident instance | `http://localhost:8080` | `POLY_APP_URL` |

Login/password `polygon` / `polygon`, database `polygon`. One DB runs
at a time per project (`./poly db up mysql` stops postgres); the data of each DB and queue is kept in its own volume between
runs. The cache keeps nothing: it starts empty and evicts when full (64 MB).

On Linux, test containers use `--network host`. On macOS/Windows they reach the service via
`host.docker.internal`, so there **the service must listen on `0.0.0.0`**, not on `127.0.0.1`.

## Preview the website

The website uses the same `tracks/` lab definitions as `./poly labs`. After adding or changing a lab,
refresh the static catalog from the repository root and start a local server.

```bash
python3 -m tools.site_catalog
python3 -m http.server --bind 127.0.0.1 --directory site 8000
```

Open [the preview](http://127.0.0.1:8000/). Include changes to `site/catalog.js` in the same commit as the lab.
The runner’s `service` field identifies incidents. Other labs are grouped by track, and `load/stage2.js`
marks labs with load testing. An incident can optionally have custom copy, artwork or a sample run
in `site/tickets.js` under its full lab ID.

## Removing project infrastructure

```bash
./poly uninstall                 # containers, volumes with DB data, network and project images (the size is shown before removing)
./poly uninstall --keep-images   # only containers and data, keep images for a quick restart
```

It shows the list and asks for confirmation (`--yes` skips it). Run it in the target project. Other working copies keep their resources.
Volumes must appear in the Compose configuration and carry the project's Compose label. An unlabelled volume
from an older restore is kept. Back it up before moving its data to a Compose-managed volume.
An image that another project's container uses is skipped. Delete the repo folder by hand.
