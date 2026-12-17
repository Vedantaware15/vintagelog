# vintagelog roadmap

Direction, longer-term ideas and detailed good first issues are in [docs/ROADMAP.md](docs/ROADMAP.md). This
file shows where the project stands today.

<!-- status:start -->
## Current status

Last reviewed: 2026-12-17. This section lists the open issues and pull requests on that date, so you can see what is known, what is being worked on and where help is welcome. The issue tracker is always more current: [open issues](https://github.com/javadzareei/vintagelog/issues), [good first issues](https://github.com/javadzareei/vintagelog/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22), [help wanted](https://github.com/javadzareei/vintagelog/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22).

### In progress

Pull requests under review or being revised:

- [#18](https://github.com/javadzareei/vintagelog/pull/18) Reject unordered parser output
- [#34](https://github.com/javadzareei/vintagelog/pull/34) Reject Worker receipt times more than five seconds ahead of the collector
- [#52](https://github.com/javadzareei/vintagelog/pull/52) Pin the PyPI publish action to v1.14.3
- [#53](https://github.com/javadzareei/vintagelog/pull/53) fix(worker): keep smaller sources deliverable in oversized runs

### Known problems

Confirmed bugs. A fix is welcome for any of them; comment on the issue first so two people do not do the same work.

- [#16](https://github.com/javadzareei/vintagelog/issues/16) Parser output that is a set gives a random row order (good first issue) - pull request #18 open
- [#23](https://github.com/javadzareei/vintagelog/issues/23) Worker hand-off accepts a received_at in the future (good first issue) - pull request #34 open
- [#36](https://github.com/javadzareei/vintagelog/issues/36) assumed_lag_hours defaults to 0, so basis=assumed can see a value at its event time (help wanted)
- [#49](https://github.com/javadzareei/vintagelog/issues/49) One large source response makes the whole Worker run undeliverable - pull request #53 open

### Good first issues

Small, self-contained tasks with acceptance criteria, suitable for a first contribution.

- [#3](https://github.com/javadzareei/vintagelog/issues/3) Audit additional example data terms and add multi-page redistributable fixtures (documentation)
- [#45](https://github.com/javadzareei/vintagelog/issues/45) Move CI off GitHub Actions that target the deprecated Node.js 20 (help wanted)

### Help wanted

Larger tasks where outside help is especially welcome.

- [#2](https://github.com/javadzareei/vintagelog/issues/2) Add a local Wrangler/Miniflare smoke-test harness for Worker deployment
- [#4](https://github.com/javadzareei/vintagelog/issues/4) Add publication calendars (weekdays, holidays, release windows) to freshness checks
- [#6](https://github.com/javadzareei/vintagelog/issues/6) Add an optional local SQLite query cache for fast `as_of` and `daily` lookups
- [#8](https://github.com/javadzareei/vintagelog/issues/8) Add CLI support for manual Worker `after=` cursor backfill beyond the 15-minute KV overlap
- [#25](https://github.com/javadzareei/vintagelog/issues/25) pandas helper for point-in-time joins with merge_asof
- [#26](https://github.com/javadzareei/vintagelog/issues/26) Source templates for FRED/ALFRED, BLS and ECB
- [#27](https://github.com/javadzareei/vintagelog/issues/27) Partition the manifest for large histories
- [#50](https://github.com/javadzareei/vintagelog/issues/50) daily() recomputes the whole vintage for every day, so long ranges are slow (performance)

### Other planned improvements

Accepted ideas and maintenance work that is not scheduled yet.

- [#17](https://github.com/javadzareei/vintagelog/issues/17) Property-based tests for as_of and vintage_as_of
- [#48](https://github.com/javadzareei/vintagelog/issues/48) Pin the PyPI publish action in release.yml to a commit SHA - pull request #52 open

<!-- status:end -->
