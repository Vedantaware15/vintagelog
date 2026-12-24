"""Tests for the declarative JSON records parser with synthetic response bodies."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from vintagelog.sources import ParseError, Series, make_json_records_parser

SERIES = (
    Series(
        series="sample",
        asset="example",
        unit="count",
        unit_norm="count",
        field="metrics.total",
    ),
)
RECEIVED_AT = datetime(2026, 12, 18, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({}, "event_time_field"),
        ({"event_time_field": ""}, "event_time_field"),
        ({"event_time_field": 42}, "event_time_field"),
        ({"event_time_field": "at", "event_time_format": "epoch"}, "event_time_format"),
        ({"event_time_field": "at", "published_time_field": ""}, "published_time_field"),
        ({"event_time_field": "at", "published_time_field": 42}, "published_time_field"),
        ({"event_time_field": "at", "reference_period_field": ""}, "reference_period_field"),
        ({"event_time_field": "at", "reference_period_field": []}, "reference_period_field"),
        ({"event_time_field": "at", "extra_fields": "label"}, "extra_fields"),
        ({"event_time_field": "at", "extra_fields": ["label", ""]}, "extra_fields"),
        ({"event_time_field": "at", "extra_fields": ["label", 42]}, "extra_fields"),
    ],
)
def test_invalid_options(options: dict[str, Any], message: str) -> None:
    """Reject malformed parser options before processing any records."""
    with pytest.raises(ValueError, match=message):
        make_json_records_parser(SERIES, options)


@pytest.mark.parametrize("options", ["data", [], ["event_time_field"], 1])
def test_non_table_options_rejected(options: Any) -> None:
    """Reject parser options that are not a TOML table instead of crashing."""
    with pytest.raises(ValueError, match="parser_options must be a table"):
        make_json_records_parser(SERIES, options)


@pytest.mark.parametrize(
    ("time_format", "raw", "expected"),
    [
        ("unix", 86401, "1970-01-02T00:00:01Z"),
        ("date", "2024-02-29", "2024-02-29T00:00:00Z"),
    ],
)
def test_time_formats_and_extra_fields(time_format: str, raw: int | str, expected: str) -> None:
    """Convert event time and copy only present requested fields."""
    parser = make_json_records_parser(
        SERIES,
        {
            "event_time_field": "metadata.observed",
            "event_time_format": time_format,
            "extra_fields": ["metadata.label", "quality", "missing", "null_field"],
        },
    )
    body = json.dumps(
        {
            "data": [
                {
                    "metadata": {"observed": raw, "label": "synthetic"},
                    "metrics": {"total": 12},
                    "quality": 0,
                    "null_field": None,
                    "not_requested": "omit",
                }
            ]
        }
    ).encode()
    assert parser(body, RECEIVED_AT) == [
        {
            "series": "sample",
            "asset": "example",
            "event_time": expected,
            "reference_period": None,
            "published_time": None,
            "value": 12,
            "extra": {"metadata.label": "synthetic", "quality": 0},
        }
    ]


def test_single_record_at_dotted_data_path() -> None:
    """Accept a single object with nested value and optional metadata."""
    parser = make_json_records_parser(
        SERIES,
        {
            "data_path": "result.record",
            "event_time_field": "at",
            "published_time_field": "publication.at",
            "reference_period_field": "publication.period",
        },
    )
    body = b"""{
      "result": {"record": {
        "at": "2026-11-01T06:00:00-05:00",
        "metrics": {"total": 7.5},
        "publication": {"at": "2026-12-01T12:00:00+01:00", "period": "2026-11"}
      }}
    }"""
    assert parser(body, RECEIVED_AT) == [
        {
            "series": "sample",
            "asset": "example",
            "event_time": "2026-11-01T11:00:00Z",
            "published_time": "2026-12-01T11:00:00Z",
            "reference_period": "2026-11",
            "value": 7.5,
            "extra": {},
        }
    ]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b'{"result": {"record": 42}}', "expected list or object at 'result.record'"),
        (b'{"result": {"record": [false]}}', "record is not an object"),
    ],
)
def test_invalid_record_container_or_item(body: bytes, message: str) -> None:
    """Reject scalars both at the selected path and within a record list."""
    parser = make_json_records_parser(
        SERIES, {"data_path": "result.record", "event_time_field": "at"}
    )
    with pytest.raises(ParseError, match=message):
        parser(body, RECEIVED_AT)
