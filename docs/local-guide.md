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
./poly setup postgres    # optional, pre-pull images and create .env
```

`start` pulls missing images automatically. `setup` without arguments uses `POLY_DB`
(default `postgres`). `setup all` prepares every engine. To change ports before starting,
copy `.env.example` to `.env` if the file is absent.

## Fix a running service

```bash
./poly start incidents/04
./poly reproduce
```

The runner prints the path to your ticket and working copy in `solutions/incidents/`.
Edit that copy. Run `./poly app logs 2 -f` to follow the new release or `./poly app shell`
to inspect PostgreSQL. `./poly check` builds and tests your changes. A failing step on the
original service is expected. `./poly hint` gives one clue at a time.

`./poly app diff` shows your changes. `./poly app reset` resets the incident data and keeps your code.
`./poly stop` stops the containers and keeps the data. See [the incident catalog](../tracks/incidents/).

## Build your own service

After [setup](#setup), run these commands from the repository root.

```bash
./poly start social/01 postgres
./poly db url
```

Choose any language and connect to the printed database URL. Start your service at
`http://localhost:8080` and return 200 for `GET /health`. See [profiles](../tracks/social/01-profiles/)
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

error: Assert failure
  --> tracks/social/01-profiles/tests/stage1/12-interests.hurl:12:0
  ...
Step 3 The interest tree: At most 3 levels, path to the root, a move takes the subtree, cycles are a 422.
```

Each run repeats earlier steps and stops at the first failure. The runner loads the required reference data
through your API before each step. Use `./poly check -v` for full requests and responses.

`./poly watch` repeats checks on a service restart or code change. Press `r` to retry, `c` to commit or `q` to quit.
`./poly start` remembers your lab. Pass a different lab to check it directly, for example `./poly check social/02`.

`./poly test social/01` runs all the contract tests at once. Save `./poly solve social/01` for the walkthrough
and interview questions after your attempt.

### Where to write code

`solutions/` is ignored by the project repository. To keep your work in its own Git repository, run the following
from the project root.

```bash
mkdir -p solutions
git -C solutions init
```

When a new step passes, `check` offers to commit your changes. You can keep separate implementations in
subdirectories such as `solutions/social-postgres/`. To work elsewhere, set `POLY_SOLUTION_DIR` in `.env`.
Automatic commits require that directory itself to be the root of your Git repository.

### JetBrains

Open the project root. The IDE can pick up `solutions/` as a second Git root. The `.run/` configurations
cover `poly check`, `poly check -v`, `poly watch` and database commands. Click a failing Hurl path in the output
to jump to the assertion.

## Monitoring

`./poly monitor up` starts Prometheus and Grafana with dashboards for the database and host.
`./poly monitor up --telemetry` also receives traces and logs from your instrumented service
through OpenTelemetry. See the [monitoring guide](../infra/monitoring/README.md).

## Commands

Commands that change the running database or depend on a consistent dataset take a lock in `.poly/`.
While an import runs, a second import, a reset or a check in this workspace will stop with a message.
Press `r` in `./poly watch` to retry after the import finishes.

```
./poly start <lab> [db]       start what the lab needs and show the task
./poly stop [--wipe]         stop everything (data is kept; --wipe deletes it)
./poly status                what is running and how to connect
./poly setup [service|all]   prepare the environment (images of the chosen services or all)
./poly doctor                check the environment
./poly uninstall             remove everything: containers, DB data, images (with confirmation)
./poly db up|down|status|url|shell|reset|logs
./poly db down --wipe        delete only the running DB's volume (including incident databases on PostgreSQL)
./poly cache|queue up|down|url|shell|reset
./poly mock up|down|url|logs|mode|reset   mocks of external systems (push gateway, search cluster)
./poly monitor up|down|status   optional: Prometheus, Grafana, dashboards; --telemetry: traces and logs of your service
./poly check [-v]            step by step: what is green, what is next, commit on a new green step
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
written to `.poly/log/poly.log`. More: [runner/README.md](../runner/README.md).

`./poly help` is the full reference. Settings (ports, default DB, the service URL) are in `.env`;
the template is `.env.example`.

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
See the [posts experiment](../tracks/social/02-posts/) for the import contract and snapshot workflow.
Individual incidents can enforce deadlines, database page budgets and recovery after a crash.

## Ports and access

| What | Address | Setting in `.env` |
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
at a time (`./poly db up mysql` stops postgres); the data of each DB and queue is kept in its own volume between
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

## Removing everything

```bash
./poly uninstall                 # containers, volumes with DB data, network and polygon images (the size is shown before removing)
./poly uninstall --keep-images   # only containers and data, keep images for a quick restart
```

It shows the list and asks for confirmation (`--yes` skips it). It only touches what belongs to the polygon.
Volumes must appear in the Compose configuration and carry the project's Compose label. An unlabelled volume
from an older restore is kept. Back it up before moving its data to a Compose-managed volume.
An image that another project's container uses is skipped. Delete the repo folder by hand.
