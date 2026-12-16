"""Regression tests for exact UTC microseconds."""

from datetime import UTC, datetime, timedelta, tzinfo

from vintagelog._time import _find_dst_transition_utc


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
