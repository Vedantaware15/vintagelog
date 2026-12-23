# vintagelog roadmap

Direction, longer-term ideas and detailed good first issues are in [docs/ROADMAP.md](docs/ROADMAP.md). This
file shows where the project stands today.

<!-- status:start -->
## Current status

Last reviewed: 2026-12-23. This section lists the open issues and pull requests on that date, so you can see what is known, what is being worked on and where help is welcome. The issue tracker is always more current: [open issues](https://github.com/javadzareei/vintagelog/issues), [good first issues](https://github.com/javadzareei/vintagelog/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22), [help wanted](https://github.com/javadzareei/vintagelog/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22).

### In progress

Pull requests under review or being revised:

- [#34](https://github.com/javadzareei/vintagelog/pull/34) Reject Worker receipt times more than five seconds ahead of the collector
- [#63](https://github.com/javadzareei/vintagelog/pull/63) Add an opt-in ECB SDMX reference-rate template
- [#72](https://github.com/javadzareei/vintagelog/pull/72) Reject hostless terms URLs and malformed source URLs
- [#77](https://github.com/javadzareei/vintagelog/pull/77) Add an optional SQLite cache for point-in-time queries
- [#78](https://github.com/javadzareei/vintagelog/pull/78) Respect source publication calendars in quality reports
- [#79](https://github.com/javadzareei/vintagelog/pull/79) Partition manifests by month and bound collection history reads

### Known problems

Confirmed bugs. A fix is welcome for any of them; comment on the issue first so two people do not do the same work.

- [#23](https://github.com/javadzareei/vintagelog/issues/23) Worker hand-off accepts a received_at in the future (good first issue) - pull request #34 open

### Good first issues

Small, self-contained tasks with acceptance criteria, suitable for a first contribution.

- [#3](https://github.com/javadzareei/vintagelog/issues/3) Audit additional example data terms and add multi-page redistributable fixtures (documentation)
- [#45](https://github.com/javadzareei/vintagelog/issues/45) Move CI off GitHub Actions that target the deprecated Node.js 20 (help wanted)
- [#89](https://github.com/javadzareei/vintagelog/issues/89) Document how many retained Worker runs a pull can handle (documentation)

### Help wanted

Larger tasks where outside help is especially welcome.

- [#4](https://github.com/javadzareei/vintagelog/issues/4) Add publication calendars (weekdays, holidays, release windows) to freshness checks - pull request #78 open
- [#6](https://github.com/javadzareei/vintagelog/issues/6) Add an optional local SQLite query cache for fast `as_of` and `daily` lookups - pull request #77 open
- [#26](https://github.com/javadzareei/vintagelog/issues/26) Source templates for FRED/ALFRED, BLS and ECB - pull request #63 open
- [#27](https://github.com/javadzareei/vintagelog/issues/27) Partition the manifest for large histories - pull request #79 open
- [#85](https://github.com/javadzareei/vintagelog/issues/85) Import historical vintages so a new store has years of point-in-time history (ALFRED first)

<!-- status:end -->
