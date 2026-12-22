# Upgrade plan: import historical vintages (ALFRED first)

Status: proposed, design discussion first, then help wanted. Related: issue #26 (source templates for
FRED/ALFRED, BLS and ECB) and pull request #63 (ECB template). Those are about collecting from now on; this plan
is about importing the past.

**Before any code is merged, someone must read FRED's API terms of use and record whether this use is allowed,
what attribution is required, and which series are excluded.** This plan does not assume the answer. See
"Terms first" below.

## Why

A point-in-time log is only useful once it has history, and vintagelog's log starts empty: a store created
today can answer "what was known on 5 November" only for dates after today. For a backtest over the last ten
years, users would have to wait ten years.

Some providers already keep their own vintage history. ALFRED (ArchivaL FRED, from the Federal Reserve Bank of
St. Louis) stores past vintages of many US economic series: for each value, the period it describes and the
real-time period during which that value was the published one. Importing that history gives a new store years
of point-in-time data on day one.

## What users get

```console
$ export FRED_API_KEY=...        # the user's own key, never written to the store
$ vintagelog import alfred --store data --source alfred.gdp --series GDP \
      --terms-url <FRED terms URL> --attribution "<required FRED attribution>"
imported 1,204 vintage rows for GDP (vintages 1991-12-04 to 2026-11-26)

$ vintagelog asof --store data --series alfred.gdp.GDP --at 2009-01-15T12:00:00Z --basis vintage
# -> the GDP value for 2008-Q3 as published before the January 2009 revision
```

## Non-goals

- Not a general FRED client. Only what is needed to import vintages into a store.
- No change to what `basis="observed"` means. Imported rows are never treated as observed in the past.
- No bypassing of terms, rate limits or access controls. HTTP 403 and 451 stay terminal, as everywhere else in
  vintagelog.

## Terms first

vintagelog's rule is that every source declares `terms_url` and `attribution`
(`vintagelog/sources.py`, `Source`). For this importer that is not enough on its own, because:

- FRED's API needs a per-user key and has its own terms of use, which may limit storing or redistributing data.
- Some FRED series belong to third parties and carry their own copyright notices; those may need permission
  before they can be stored or shared, even if FRED serves them.

So the first pull request for this work is documentation only: a section in this file that links FRED's
current terms, quotes the relevant points in the author's own words, says whether a user's private store and a
public Git store are each allowed, and lists how the importer will skip or warn on series with third-party
notices. The maintainer approves that section before any importer code is merged.

## The design question: how imported rows become "known"

Read `docs/DESIGN.md` sections 2 and 3 first. Today:

- `available_time` always equals `first_observed_time`, the moment this collector saw the value. It is never
  backdated.
- `basis="assumed"` can date an original row earlier (from `assumed_available_time`), but it gates every
  revision by its own `first_observed_time`. That rule is right for collected data and wrong for imported
  vintages: every imported revision would have the import time as its first observation, so the past
  revisions ALFRED knows about would all appear to happen on the day of the import.

Proposed solution, for discussion on the tracking issue:

1. Imported rows keep honest receipt times: `first_observed_time` and `available_time` are the import time.
   `basis="observed"` therefore never sees them before the import, which keeps the existing guarantee intact.
2. Each imported row stores the provider's real-time start in a new field, `vintage_time` (UTC instant), and
   `backfill_provenance = "provider_vintage"`.
3. A new query basis, `basis="vintage"`, uses `vintage_time` as `known_from` for originals **and** revisions,
   and is labelled as an estimate (`is_estimate=True`), like `assumed`. Rows without `vintage_time` fall back to
   the `assumed` rules, so mixed stores (imported history plus live collection) answer sensibly.
4. Because ALFRED gives vintage **dates**, not times, `vintage_time` is the end of that date in the source's
   declared release time zone unless the source declares a release time (for example `08:30` in
   `America/New_York`). Ending the day late errs on the side of not seeing a value too early.

Alternatives to weigh: reuse `assumed_available_time` and relax the revision rule only for
`provider_vintage` rows (smaller change, but it blurs what `assumed` means); or keep imported vintages in a
separate store and join at query time (no schema change, but harder to use).

The chosen design needs a schema note: either a new optional field in schema 3, or schema 4 with readers still
accepting 1 to 3. The maintainer decides; the plan below assumes a new optional field.

## Step-by-step (after the terms section and the design are approved)

### Step 1: the `vintage` basis in queries

1. In `vintagelog/load.py`, add `"vintage"` to `BASES` and extend the `known_from` logic (`_known_from_dt` and
   the code around `basis == "assumed"`) so that rows with `vintage_time` use it for originals and revisions
   alike, and rows without it follow the `assumed` rules.
2. Set `basis` and `is_estimate=True` in the outputs of `as_of()`, `vintage_as_of()` and `daily()`.
3. Accept `--basis vintage` in the CLI commands that take `--basis` (`vintagelog/cli.py`).
4. Tests in `tests/` with hand-written rows: an original and two revisions with increasing `vintage_time`,
   queried before, between and after each vintage; the same rows under `observed` (nothing before import
   time) and `assumed`; a mixed series where live rows follow imported ones.

### Step 2: storing imported rows

1. Add `vintage_time` to the observation schema and to the manifest/verify checks (`vintagelog/store.py`,
   `docs/DESIGN.md` table in section 2). It must be a UTC instant no later than `first_observed_time`.
2. Add a write path for imported batches that goes through `Store.transaction()` and the existing commit
   functions, so imports get the same locking, journal, crash recovery and manifest update as collection.
3. Keep the raw provider response: archive each API response body under `raw/<source>/...` exactly as
   collection does, and point each row's `raw` field at it.
4. Re-running the same import must be a no-op (same rows, same keys). Importing a newer set of vintages adds
   only the new ones.

### Step 3: the ALFRED importer

1. New module `vintagelog/importers/alfred.py`, standard library only (`urllib.request`, `json`).
2. Read the key from `FRED_API_KEY` only. Never log it, never write it to the store, never put it in an error
   message (the request URL contains it, so scrub URLs before storing `endpoint`).
3. Use the FRED API's series observations endpoint with the real-time range set to cover all vintages and the
   output type that returns one row per (date, real-time period). Paginate with the documented limit and
   offset. Respect `Retry-After` on 429 and back off on 5xx, reusing `vintagelog/http.py`.
4. Map each row: `event_time` from the observation date (the provider's period start, at `00:00:00Z`, as the
   `date` format does today), `reference_period` from the series frequency, `value` as returned (ALFRED uses
   `"."` for missing; store it and mark `validation = "fail"` with `missing_or_not_numeric`, as the collector
   does), `vintage_time` from the real-time start as described above.
5. Before importing, fetch the series metadata and stop with a clear message if its notes show a third-party
   copyright, unless the user passes an explicit flag that is documented as "I have permission".
6. CLI: `vintagelog import alfred --store DIR --source ID --series SERIES [--series ...] --terms-url URL
   --attribution TEXT [--release-time HH:MM --release-tz ZONE]`.
7. Tests use recorded synthetic responses (made up, not copied from FRED) in `tests/fixtures/`, a fake HTTP
   layer, and cover: pagination, missing values, a 429 then success, a 403 that stops the import, a re-run that
   adds nothing, and the third-party-notice stop.

### Step 4: docs

1. A **Historical vintages** section in the README with the example above and a plain explanation of the three
   bases.
2. `docs/DESIGN.md`: the new field, the new basis, the import write path.
3. An example config in `examples/` that a user copies and fills in with their own key and the attribution
   text required by the terms.

## How to split the work

| Part | Depends on | Size |
|---|---|---|
| Terms section in this file | nothing | small, but needed first |
| Design agreement on the tracking issue | nothing | discussion |
| Step 1, `vintage` basis | design | medium |
| Step 2, storing imported rows | design | medium |
| Step 3, ALFRED importer | steps 1, 2 and the terms section | medium |
| Step 4, docs | step 3 | small |

Please comment on the tracking issue before starting a part.

## Done when

- The terms section is written and approved, and the importer enforces what it says.
- A user with their own FRED key can import a series' full vintage history into a store, query it with
  `basis="vintage"`, and see that `basis="observed"` is unchanged.
- Imports are atomic, idempotent and verified by `vintagelog verify`.
- Tests are offline and synthetic; the runtime stays standard library only.

## Risks

- **Terms.** The biggest risk. Handled by the terms-first step and by refusing series with third-party notices.
- **False precision.** Vintage dates have no time of day. Handled by the conservative end-of-day default and by
  labelling `vintage` results as estimates.
- **Schema change.** Older vintagelog versions must not misread new rows. Handled by the maintainer's schema
  decision and by tests that read stores written before and after the change.
