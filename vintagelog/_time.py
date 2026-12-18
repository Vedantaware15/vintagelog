"""UTC timestamp parsing, microsecond formatting, ordering keys, and timezone cutoffs."""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

_SUBSECOND_RE = re.compile(r"[Tt ]\d{2}:\d{2}:\d{2}[.,]\d+")
NONEXISTENT_POLICIES = frozenset({"shift_forward", "shift_backward", "raise"})


def _convert_timezone(value: datetime, target: tzinfo) -> datetime:
    try:
        return value.astimezone(target)
    except OverflowError as exc:
        raise ValueError("timestamp is outside the supported UTC date range") from exc


def parse_utc(value: str) -> datetime:
    """Parse a timezone-aware ISO-8601 timestamp string and convert it to UTC.

    Raises ``ValueError`` if ``value`` is not a string, cannot be parsed, or lacks a timezone
    offset, or converts outside the supported UTC date range.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected timezone-aware ISO-8601 string, got {value!r}")
    cleaned = value.strip()
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"naive timestamp is not allowed: {value!r}")
    return _convert_timezone(dt, UTC)


def has_subsecond_precision(value: str) -> bool:
    """Return True when an ISO-8601 timestamp string includes fractional seconds."""
    return bool(isinstance(value, str) and _SUBSECOND_RE.search(value))


def strict_eligible_at(value: str) -> datetime:
    """Return the earliest UTC instant at which a stored receipt timestamp is eligible in strict mode.

    Timestamps stored with subsecond precision (including ``.000000Z``) are eligible at their
    exact parsed UTC instant. Legacy or second-only timestamps without fractional seconds may have
    been floored from a later subsecond instant, so in strict mode they become eligible at the
    next whole second (``parsed + 1s``).
    """
    dt = parse_utc(value)
    if not has_subsecond_precision(value):
        return dt + timedelta(seconds=1)
    return dt


_FRACTION_RE = re.compile(r"[Tt ]\d{2}:\d{2}:\d{2}(?:[.,](\d+))?")


def millisecond_clock_ceiling(value: str) -> datetime:
    """Return the end of the clock tick that a timestamp from a millisecond clock stands for.

    JavaScript clocks, such as the Worker's, count whole milliseconds, so a receipt time they
    report is the start of a tick that the response arrived somewhere inside. Older Workers
    padded that value with three zeros, which made it look exact to the microsecond. To keep a
    receipt from being known before it arrived, the value is moved to the end of its tick: one
    millisecond for ``.123Z`` or ``.123000Z``, one tenth of a second for ``.1Z`` and one second
    when there is no fraction. A fraction with non-zero digits after the third is kept as given.
    """
    dt = parse_utc(value)
    match = _FRACTION_RE.search(value)
    fraction = (match.group(1) if match else None) or ""
    digits = len(fraction)
    if digits > 3 and fraction[3:].strip("0") == "":
        digits = 3
    if digits > 3:
        return dt
    return dt + timedelta(microseconds=10 ** (6 - digits))


def iso_utc(t: datetime | None, *, timespec: str = "microseconds") -> str | None:
    """Format a timezone-aware ``datetime`` as a UTC ISO-8601 string ending in ``Z``."""
    if t is None:
        return None
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("naive datetime is not allowed; pass a timezone-aware datetime")
    return t.astimezone(UTC).isoformat(timespec=timespec).replace("+00:00", "Z")


def iso_event(t: datetime | None) -> str | None:
    """Format an event or publication instant in UTC, preserving subseconds whenever non-zero."""
    if t is None:
        return None
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("naive datetime is not allowed; pass a timezone-aware datetime")
    utc = t.astimezone(UTC)
    timespec = "microseconds" if utc.microsecond else "seconds"
    return utc.isoformat(timespec=timespec).replace("+00:00", "Z")


def obs_order_key(row: Mapping[str, Any]) -> tuple[datetime, str, int]:
    """Return the deterministic chronological receipt key for an observation record.

    Orders by parsed UTC ``first_observed_time``, breaking ties by ``run_id``, then
    ``source_order`` (default 0 for schema-1 rows).
    """
    first_obs = row.get("first_observed_time")
    if not isinstance(first_obs, str):
        raise ValueError(f"invalid first_observed_time: {first_obs!r}")
    run_id = row.get("run_id")
    if run_id is not None and not isinstance(run_id, str):
        raise ValueError(f"invalid run_id: {run_id!r}")
    source_order = row.get("source_order", 0)
    if isinstance(source_order, bool) or not isinstance(source_order, int):
        raise ValueError(f"invalid source_order: {source_order!r}")
    return (
        parse_utc(first_obs),
        run_id or "",
        source_order,
    )


def make_run_id(started: datetime) -> str:
    """Build a collision-resistant, chronologically sortable UTC run identifier.

    Format: ``YYYYMMDDTHHMMSSZ-<ffffff>-<8hex>``. Sorts strictly after legacy ``YYYYMMDDTHHMMSSZ``
    identifiers from the same second and in chronological order across seconds and microseconds.
    """
    if started.tzinfo is None or started.utcoffset() is None:
        raise ValueError("naive datetime is not allowed for run_id")
    utc = started.astimezone(UTC)
    return f"{utc.strftime('%Y%m%dT%H%M%S')}Z-{utc.microsecond:06d}-{secrets.token_hex(4)}"


def _find_dst_transition_utc(lo: datetime, hi: datetime, tz: Any) -> datetime:
    """Binary-search the exact UTC instant (microsecond resolution) where ``tz`` changes offset."""
    off_lo = lo.astimezone(tz).utcoffset()
    tick = timedelta(microseconds=1)
    lo_us = 0
    hi_us = (hi - lo) // tick
    while lo_us < hi_us:
        mid_us = (lo_us + hi_us) // 2
        mid = lo + mid_us * tick
        if mid.astimezone(tz).utcoffset() == off_lo:
            lo_us = mid_us + 1
        else:
            hi_us = mid_us
    return lo + lo_us * tick


def resolve_local_cutoff(
    d: date,
    decision_time: time,
    *,
    nonexistent: str = "shift_forward",
) -> datetime:
    """Resolve a calendar ``date`` and ``decision_time`` into an exact UTC ``datetime``.

    - A naive ``decision_time`` (``tzinfo is None``) is interpreted in UTC.
    - A timezone-aware ``decision_time`` is combined with ``d`` *before* resolving ``utcoffset()``,
      so date-dependent IANA zones (such as ``ZoneInfo("Europe/Paris")``) use the offset active on
      date ``d``.
    - Ambiguous local times (DST fall-back folds) preserve ``decision_time.fold`` (``fold=0`` is
      the earlier occurrence; ``fold=1`` is the later occurrence).
    - Nonexistent local times (DST spring-forward gaps) follow ``nonexistent``:
        - ``"shift_forward"`` (default): the exact first valid instant after the gap.
        - ``"shift_backward"``: one microsecond before the transition (last valid instant before
          the gap).
        - ``"raise"``: raise ``ValueError``.

    Raises ``ValueError`` if timezone conversion exceeds the supported date range.
    """
    if nonexistent not in NONEXISTENT_POLICIES:
        raise ValueError(f"nonexistent must be one of {sorted(NONEXISTENT_POLICIES)}")
    if decision_time.tzinfo is None:
        return datetime.combine(d, decision_time, tzinfo=UTC)
    tz = decision_time.tzinfo
    local = datetime.combine(d, decision_time)
    if local.utcoffset() is None:
        raise ValueError(f"decision_time tzinfo {tz!r} returned undefined utcoffset on {d.isoformat()}")
    utc = _convert_timezone(local, UTC)
    roundtrip = _convert_timezone(utc, tz)
    if roundtrip.date() != d or roundtrip.time() != decision_time.replace(tzinfo=None, fold=0):
        # Nonexistent local time (DST spring-forward gap).
        if nonexistent == "raise":
            raise ValueError(
                f"nonexistent local time {d.isoformat()}T{decision_time.replace(tzinfo=None).isoformat()} "
                f"in timezone {tz}"
            )
        t0 = _convert_timezone(local.replace(fold=0), UTC)
        t1 = _convert_timezone(local.replace(fold=1), UTC)
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        if lo == hi:
            # Fixed-offset or degenerate tzinfo; fall back to utc.
            return utc
        transition = _find_dst_transition_utc(lo, hi, tz)
        if nonexistent == "shift_backward":
            return transition - timedelta(microseconds=1)
        return transition
    return utc
