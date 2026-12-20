# Contributing to vintagelog

Thank you for your interest in contributing to `vintagelog`.

## Design constraints

- **Zero runtime dependencies**: `vintagelog` runs on the Python 3.11+ standard library only. Development-only tools (`pytest`, `ruff`) are allowed under the `dev` extra.
- **Zero npm runtime packages**: `worker/worker.js` uses standard Web APIs only and is tested with Node's built-in test runner (`node --test`).
- **Provider terms come first**: every example or contributed source must explicitly allow automated collection and storage. Cite the provider's official terms URL in `terms_url` and include any required `attribution`. Never add code that bypasses rate limits, geographic blocks (e.g. HTTP 451), access refusals (HTTP 403), licences, or authentication controls.
- **Deterministic, offline tests**: tests must not perform network I/O and must use small synthetic fixtures only.

## Development setup

```bash
python -m pip install -e ".[dev]"
```

Run the full quality gate before opening a pull request:

```bash
ruff check .
python -m pytest -q
node --test worker/worker.test.mjs
```

## Coding standards

- Use Python 3.11+ type annotations on every public function, method, and class.
- Write concise, clear docstrings for every public symbol.
- Keep all code, comments, documentation, and commit messages in English.
- Add regression tests for every bug fix and unit tests for every new feature.

## Adding a new source

Sources do not need to be added to the core library — you can declare them in a TOML config file (using `parser = "json_records"` or a `"my_module:parse_fn"` reference) or publish them as a separate package exposing the `vintagelog.sources` Python entry point group.

If you propose adding a reusable parser or example source to `examples/`:

1. Verify that the provider's official terms permit automated collection and local storage.
2. Include `terms_url` and `attribution` in the source definition.
3. Add a synthetic fixture in `tests/fixtures.py` and unit tests verifying parsing, unit normalization, `reference_period` (when applicable), and validation.

## Changelog line

Please do not edit `CHANGELOG.md` in a pull request. Instead, fill in the
"Changelog line" section of the pull request description with one sentence
for users, or `none` for tests, CI and docs-only changes. The maintainer adds
these lines to `CHANGELOG.md` at release time, so pull requests merged on the
same day never conflict there.

## Recognition

Every merged pull request is credited in [CONTRIBUTORS.md](CONTRIBUTORS.md) and
in the release notes, and issue reports, reviews and discussion count as
contributions too. [GOVERNANCE.md](GOVERNANCE.md#recognition) has the details.

## Code of Conduct

Everyone who takes part in this project is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
