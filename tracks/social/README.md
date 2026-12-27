# System design in code · #TAG

Build one photo-sharing backend across a series of connected labs. Choose any language and PostgreSQL, MySQL or MongoDB.
The contract comes first. You own the data model, transaction boundaries, caching and delivery guarantees.

Start with profiles. Keep the same service as you add features. Run `./poly check --all` to catch
regressions in earlier labs. If you want to work on an existing service, [pick an incident](../incidents/).

| # | Lab | What happens in the story |
|---|---|---|
| 01 | [Profiles and registration](01-profiles/) | MVP: reference data, sign-up, profiles, people search |
| 02 | [Posts and hashtags](02-posts/) | users start posting photos and videos; the old app's posts move over |
| 03 | [Follows, private accounts, blocks](03-graph/) | social graph and visibility |
| 04 | [Likes and comments](04-likes/) | counters, viral posts, everyone at once |
| 05 | [Home feed](05-feed/) | the most loaded endpoint in the product |
| 06 | [Notifications](06-notifications/) | "X and 5 others liked your photo" |
| 07 | [24-hour stories](07-stories/) | content that disappears |
| 08 | [Search, trends, analytics](08-search/) | people search, trends, the search cluster |

## How a lab works

```bash
./poly start social/01 postgres  # from the platform clone, or choose mysql / mongo
cd ../social
./poly db url                    # connection string for your service
# ... design the schema, write the service at the printed address (any language) ...
./poly check                     # step by step: what is green, what is next (or keep ./poly watch open)
./poly solve social/01           # walkthrough and interview questions — LAST
```

The tests talk to your service **only over HTTP**. They don't care how your schema is built,
but they do check that the data cannot be broken through the API.

## Test a design under load

Once the contract passes, labs [02](02-posts/), [03](03-graph/) and [04](04-likes/) each offer a second stage.
Work through these stages in order. Each lab extends the previous import API. Start with an empty database and follow the snapshot instructions.
Use `./poly verify` to check answers before and after the load. Compare runs on the same machine and dataset.

| Lab | Experiment |
|---|---|
| Posts | Change one index. What happens to the cost of writing a post and reading a popular tag? |
| Follows | Compare the cost of listing followers for a celebrity and an ordinary author. What changes for a private profile? |
| Likes | Send concurrent writes to a viral post. Does the list still agree with the counter after the load? |

`./poly report list` shows saved runs. Use `./poly report --compare <run>` to compare the latest result
with a baseline. Explain which cost moved and which workload would make you choose differently.
