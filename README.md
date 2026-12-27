# Tests are green. But production is on fire.

[![CI](https://github.com/ArtUkrainskiy/testsaregreen/actions/workflows/ci.yml/badge.svg)](https://github.com/ArtUkrainskiy/testsaregreen/actions/workflows/ci.yml)
[Website](https://testsaregreen.com/) · [Local setup](docs/local-guide.md) · [Incidents](tracks/incidents/) · [System design labs](tracks/social/) · [MIT](LICENSE)

**Practice the production work you rarely get to repeat.** Build a service or take over a running one. Reproduce a failure, change the code and measure how your decisions hold up under load.

Built for mid-level through staff software engineers practicing system design, site reliability engineering (SRE) and incident response. All labs are free and run on your machine.

## Your first incident · A one-column migration takes the app down

Release 2.4 passes the contract tests on a quiet database. During the day, an analyst runs a report while 2.3 is still taking writes. Eight seconds into the exercise, 2.4 starts. Suddenly even requests to 2.3 time out. **What would you stop first?**

You need Git, Docker with Compose v2 and Python 3.9+ (WSL2 on Windows). The Python service, PostgreSQL, test tools and data come with the [ticket](tracks/incidents/04-stopped-by-a-migration/). Poly assigns [local ports](docs/local-guide.md#ports-and-access) to each project.

```bash
git clone https://github.com/ArtUkrainskiy/testsaregreen.git
cd testsaregreen
./poly start incidents/04
cd ../stopped-by-a-migration
./poly reproduce
```

1. **Observe the failure.** Watch the 60-second run. In another terminal, use `./poly app shell` to inspect PostgreSQL while requests are stuck. Record who is waiting for whom.
2. **Repair the release.** Open `README.md` in the new project and edit the code next to it. Leave the running 2.3 code alone. `./poly hint` gives one clue at a time.
3. **Prove it.** Run `./poly check` to rebuild and test. The report must finish, requests must succeed with p99 under one second, and 2.4 must see writes made through 2.3.
4. **Compare.** Run `./poly reproduce` again. Then read `./poly solve incidents/04` for the walkthrough and interview questions. Run `./poly stop` to shut down the containers and keep your data.

## Choose an incident by the skill you want to practice

Each ticket stands alone. Run `./poly labs` for the full catalog. To try one of these examples, run its start command from the platform root, change to the printed project folder and run `./poly reproduce`.

| Skill | What users see | Start |
| --- | --- | --- |
| [Failure isolation and delivery guarantees](tracks/incidents/01-slow-gateway/) | A slow push provider freezes profile reads. Can you also survive a process crash without losing or duplicating a push? | `./poly start incidents/01` |
| [Transactions and idempotency](tracks/incidents/02-wrong-counters/) | Every request succeeds, yet the like count disagrees with the list. Fix concurrent writes, repeated taps and old data. | `./poly start incidents/02` |
| [Latency and capacity](tracks/incidents/03-slow-feed/) | A feed works on staging and stalls on 800,000 posts. Keep p95 below 500 ms under load for different kinds of readers. | `./poly start incidents/03` |
| [Online schema changes](tracks/incidents/04-stopped-by-a-migration/) | A release blocks the old version. Keep both versions working while the report runs. | `./poly start incidents/04` |

## Design a system and live with your decisions

In [a series of connected labs](tracks/social/) you build the backend of **#TAG**, a photo-sharing service. Start with profiles and an HTTP contract. Later, a block must change what a reader sees in their feed, and a spike in likes must leave the counts correct. Earlier decisions carry over.

```bash
./poly start social/01 postgres  # from the platform root
cd ../social
```

Write your service in any language using PostgreSQL, MySQL or MongoDB. Return HTTP 200 from `GET /health` at the address shown by `./poly start`, then run `./poly check`. Use `./poly check --all` as the service grows.

**Measure a design change.** In labs 02–04, implement the import API and load generated history. The [posts lab](tracks/social/02-posts/) starts with 50,000 users and over 420,000 posts. Compare two designs on the same snapshot with k6, then verify the answers again. The reports show the cost of your choices on your machine.

## Rehearse for a system design interview

Pick one [incident](tracks/incidents/#interview-practice) and keep the walkthrough closed. Sketch the request path, predict where it will fail and test your prediction. Bring a before-and-after measurement to the discussion. Explain one alternative you rejected, how you would roll out the change and which signal would make you roll it back.

## Pick up where you left off

Run `./poly` in a terminal to choose a project and an action. Inside a working copy it opens that project's menu.
`./poly progress` shows the last check, the best result and the first step that failed, even with Docker stopped.
Use `./poly start` in that folder to resume its services.

## Find your way around

- [Local guide](docs/local-guide.md) covers commands, editor setup, ports, data and cleanup. `./poly help` lists every command.
- [Monitoring](infra/monitoring/) includes Prometheus and Grafana. Add OpenTelemetry to your service to follow a request across components.
- [Runner](runner/) explains how the checks work. [Lab definitions](tracks/) contain the tickets, API contracts, fixtures and tests. Your work lives in separate Git repositories. Use `./poly projects` to find them. [Switch projects or access the old shared setup](docs/local-guide.md#switch-between-projects).
- [Tests](tests/) cover the harness. Run `python3 -m unittest discover tests` and `./poly lint` after changing it.
