"""Typed value comparison, full-state revisions, explicit assumed lag and Worker clock precision."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.fixtures import make_test_registry
from tests.test_landing import worker_source
from vintagelog import collect, http, landing, load, sources
from vintagelog._time import millisecond_clock_ceiling
from vintagelog._values import same_state, same_value
from vintagelog.store import Store

QUICKSTART = Path(__file__).resolve().parents[1] / "examples" / "quickstart.toml"
DAY1 = "2026-11-06T00:00:00Z"
DAY2 = "2026-11-07T00:00:00Z"
T0 = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)


def _registry(tmp_path: Path, name: str, **replacements: str) -> sources.Registry:
    text = QUICKSTART.read_text(encoding="utf-8")
    for old, new in replacements.items():
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / f"{name}.toml"
    path.write_text(text, encoding="utf-8")
    return sources.load_config(path).registry


def _collect(root: Path, registry: sources.Registry, records: list[dict[str, object]], at: datetime) -> None:
    body = json.dumps({"data": records}).encode()

    def fetch(url: str, **_kwargs: object) -> http.FetchResult:
        return http.FetchResult(url=url, status=200, body=body, received_at=at)

    collect.run(
        root,
        registry,
        sources=["demo_index"],
        backfill=False,
        trigger="test",
        collector_commit=None,
        fetcher=fetch,
        now=lambda: at,
        dataset="vintagelog-quickstart",
    )


def _stored(root: Path) -> list[dict[str, object]]:
    return sorted(Store(root).observations(), key=lambda r: str(r["first_observed_time"]))


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        (True, 1, False),
        (1, 1.0, False),
        (True, 1.0, False),
        ("1", 1, False),
        (1.0, 1.0, True),
        ({"b": 1, "a": [1, 2]}, {"a": [1, 2], "b": 1}, True),
        ({"a": 1}, {"a": 1.0}, False),
        (None, None, True),
    ],
)
def test_same_value_compares_type_and_content(a: object, b: object, same: bool) -> None:
    assert same_value(a, b) is same


def test_same_state_treats_missing_issues_as_none() -> None:
    row = {"value": "5", "validation": "ok", "value_norm": 5.0, "unit_norm": "u"}
    assert same_state(row, dict(row, issues=[]))
    assert not same_state(row, dict(row, unit_norm="v"))


def test_a_change_of_json_type_is_stored_and_returned_as_a_revision(tmp_path: Path) -> None:
    registry = _registry(tmp_path, "types")
    root = tmp_path / "store"
    _collect(root, registry, [{"event_time": DAY2, "value": 1}], T0)
    _collect(root, registry, [{"event_time": DAY2, "value": 1.0}], T0 + timedelta(hours=1))

    first, second = _stored(root)
    assert first["value"] == 1 and type(first["value"]) is int
    assert type(second["value"]) is float
    assert second["revises"] == {"value": 1, "first_observed_time": first["first_observed_time"]}

    rows = load.rows(Store(root), "demo.index")
    before = load.as_of(rows, T0 + timedelta(minutes=30))
    after = load.as_of(rows, T0 + timedelta(hours=2))
    assert before is not None and type(before["value"]) is int
    assert after is not None and type(after["value"]) is float


@pytest.mark.parametrize(
    ("change", "field", "expected"),
    [
        ({"scale = 1.0": "scale = 2.0"}, "value_norm", 100.0),
        ({'unit_norm = "index_0_100"': 'unit_norm = "index_points"'}, "unit_norm", "index_points"),
    ],
    ids=["scale", "unit_norm"],
)
def test_queries_return_a_changed_normalisation(
    tmp_path: Path, change: dict[str, str], field: str, expected: object
) -> None:
    root = tmp_path / "store"
    _collect(root, _registry(tmp_path, "old"), [{"event_time": DAY2, "value": "50"}], T0)
    later = T0 + timedelta(hours=1)
    _collect(root, _registry(tmp_path, "new", **change), [{"event_time": DAY2, "value": "50"}], later)

    rows = load.rows(Store(root), "demo.index")
    for basis in ("observed", "assumed"):
        got = load.as_of(rows, later + timedelta(hours=1), basis=basis)
        assert got is not None
        assert got[field] == expected, basis
        assert got["first_observed_time"] == "2026-11-07T13:00:00.000000Z"
        early = load.as_of(rows, later - timedelta(minutes=1), basis=basis)
        assert early is not None and early[field] != expected


def test_toml_without_assumed_lag_leaves_it_unset(tmp_path: Path) -> None:
    registry = _registry(tmp_path, "nolag", **{"assumed_lag_hours = 2.0\n": ""})
    assert registry["demo_index"].assumed_lag is None


def test_late_rows_without_a_lag_are_not_moved_before_receipt(tmp_path: Path) -> None:
    registry = _registry(tmp_path, "nolag", **{"assumed_lag_hours = 2.0\n": ""})
    root = tmp_path / "store"
    published = "2026-11-06T06:00:00Z"
    _collect(
        root,
        registry,
        [
            {"event_time": DAY2, "value": "52"},
            {"event_time": DAY1, "value": "51"},
            {"event_time": "2026-11-05T00:00:00Z", "value": "50", "published_time": published},
        ],
        T0,
    )
    by_event = {r["event_time"]: r for r in _stored(root)}
    received = "2026-11-07T12:00:00.000000Z"
    assert by_event[DAY1]["backfill"] is True
    assert by_event[DAY1]["assumed_available_time"] == received
    assert by_event["2026-11-05T00:00:00Z"]["assumed_available_time"] == "2026-11-06T06:00:00.000000Z"
    assert by_event[DAY2]["assumed_available_time"] == received


def test_an_explicit_lag_still_dates_late_rows_from_event_time(tmp_path: Path) -> None:
    root = tmp_path / "store"
    records: list[dict[str, object]] = [
        {"event_time": DAY2, "value": "52"},
        {"event_time": DAY1, "value": "51"},
    ]
    _collect(root, _registry(tmp_path, "lag"), records, T0)
    by_event = {r["event_time"]: r for r in _stored(root)}
    assert by_event[DAY1]["assumed_available_time"] == "2026-11-06T02:00:00.000000Z"


@pytest.mark.parametrize(
    ("reported", "known"),
    [
        ("2026-11-06T00:00:00.250Z", "2026-11-06T00:00:00.251000+00:00"),
        ("2026-11-06T00:00:00.250000Z", "2026-11-06T00:00:00.251000+00:00"),
        ("2026-11-06T00:00:00.999Z", "2026-11-06T00:00:01+00:00"),
        ("2026-11-06T00:00:00.2Z", "2026-11-06T00:00:00.300000+00:00"),
        ("2026-11-06T00:00:00Z", "2026-11-06T00:00:01+00:00"),
        ("2026-11-06T00:00:00.250123Z", "2026-11-06T00:00:00.250123+00:00"),
    ],
)
def test_worker_receipt_times_move_to_the_end_of_their_tick(reported: str, known: str) -> None:
    assert millisecond_clock_ceiling(reported).isoformat() == known
    registry = make_test_registry()
    src = worker_source(registry, "altme_fng", 200, b"{}", datetime(2026, 11, 6, tzinfo=UTC))
    src["received_at"] = reported
    res = landing.replay(src)
    assert res.received_at is not None and res.received_at.isoformat() == known
