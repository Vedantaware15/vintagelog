"""Regression tests for exact UTC microseconds."""

from datetime import UTC, date, datetime, time, timedelta, tzinfo

import pytest

from vintagelog._time import _find_dst_transition_utc, parse_utc, resolve_local_cutoff


def test_transition_with_subsecond_boundary() -> None:
    change = datetime(2400, 3, 9, 7, microsecond=1, tzinfo=UTC)

    class TestZone(tzinfo):
        def utcoffset(self, dt: datetime | None) -> timedelta:
            assert dt is not None
            return timedelta(hours=int(dt.replace(tzinfo=UTC) >= change))

        def dst(self, dt: datetime | None) -> timedelta:
            return timedelta(0)

    step = timedelta(seconds=1)
    assert _find_dst_transition_utc(change - step, change + step, TestZone()) == change


@pytest.mark.parametrize(
    ("stamp", "day", "local_time"),
    [
        ("0001-01-01T00:00:00+01:00", date.min, time.fromisoformat("00:00+01:00")),
        ("9999-12-31T23:59:59-01:00", date.max, time.fromisoformat("23:59:59-01:00")),
    ],
)
def test_utc_conversion_rejects_offsets_beyond_datetime_bounds(
    stamp: str, day: date, local_time: time
) -> None:
    with pytest.raises(ValueError, match="outside the supported UTC date range"):
        parse_utc(stamp)
    with pytest.raises(ValueError, match="outside the supported UTC date range"):
        resolve_local_cutoff(day, local_time)
