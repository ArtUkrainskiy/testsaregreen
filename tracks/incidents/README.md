# Incident response for developers

Each ticket comes with a running Python service, PostgreSQL, a way to reproduce the problem
and tests for the repair. Pick any ticket. You can start here without building the [social service](../social/).

| Ticket | Practice | What the tests cover |
|---|---|---|
| [04 · A migration stopped the service](04-stopped-by-a-migration/) | Online schema changes | A report runs during a release. Both versions must handle writes. |
| [01 · The app froze](01-slow-gateway/) | Dependency failures | A slow gateway, a 503 and a process crash test responsiveness and delivery. |
| [02 · The numbers do not add up](02-wrong-counters/) | Transactions and idempotency | Two instances handle concurrent and repeated requests. Historical counts must agree too. |
| [03 · The feed is slow since Monday](03-slow-feed/) | Performance and capacity | Readers follow anywhere from zero to 3,000 authors. The checks limit database work and tail latency. |

## How it works

```bash
./poly start incidents/04
./poly reproduce
```

Read the ticket in `solutions/incidents/04-stopped-by-a-migration/README.md`. Edit the code in that
folder. Starting the same ticket again keeps your files. It restores a missing README.

1. Reproduce the symptom. Inspect service logs with `./poly app logs -f` and open PostgreSQL with
   `./poly app shell`. For ticket 04, follow release 2.4 with `./poly app logs 2 -f`.
2. Write down your hypothesis and what would disprove it. Use `./poly hint` for one clue at a time.
3. Make a change and run `./poly check`. It rebuilds your copy and stops at the first failing step.
4. Repeat `./poly reproduce` and compare your measurements. Read `./poly solve incidents/04` last.

## Working with the service

- **Your code.** `./poly app diff` compares your working copy with the starter. For a history of changes,
  initialize a Git repository inside `solutions/` and commit the starter before editing it.
- **Your data.** Each incident has its own database. `./poly app reset` resets the data and keeps your code.
  The migration runner applies `migrations/*.sql` in filename order and skips files already applied.
  Ticket 04 starts each rollout from the pre-release database.
- **Ports.** Stop your own service on 8080 first. Tickets 02 and 04 also use 18082 for the second instance.
  See [local settings](../../docs/local-guide.md#ports-and-access) to change ports.
- **What counts.** You choose the implementation. The tests check API behavior, delivery and recovery,
  and some tickets also set limits on latency or database work.

## Interview practice

Before opening the walkthrough, give a teammate a short incident review. Use the following questions
to go beyond the automated checks. Rollout decisions and trade-offs are for you to defend.

| Ticket | Question to answer with evidence from your run |
|---|---|
| 04 | Draw the wait chain during the release. What can you safely stop? After the first 2.4 write, what would a rollback have to preserve? |
| 01 | A provider accepted a push just before your process died. What can you prove about delivery? Which guarantee depends on the provider? |
| 02 | Show a pair of concurrent requests that can corrupt the count. How would you repair existing data while writes continue? |
| 03 | Compare readers with zero and 3,000 follows. Which metric would reveal a regression for the smaller group if the overall p95 stayed flat? |

Record the failing input, one measurement before and after the change, and one alternative you ruled out.
Finish with a condition that would make you halt the rollout. Re-run the incident to test any claim you can.
