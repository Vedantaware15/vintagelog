"""Offline oracle for point-in-time revision visibility."""

from datetime import UTC, datetime, timedelta
from random import Random

import pytest

from vintagelog.load import as_of, vintage_as_of


@pytest.mark.parametrize("basis", ("observed", "assumed"))
def test_queries_match_revision_history_oracle(basis: str) -> None:
    rng = Random(2718)
    origin = datetime(2026, 1, 1, tzinfo=UTC)
    tick = timedelta(microseconds=1)
    for _ in range(12):
        records = []
        for day in range(3):
            event = origin + timedelta(days=day)
            receipts = sorted(rng.sample(range(1, 12), rng.randint(1, 5)))
            for seq, hour in enumerate(receipts):
                observed = event + timedelta(hours=hour)
                available = observed + timedelta(minutes=rng.randint(0, 59))
                tag = f"{day}-{seq}"
                row = {
                    "event_time": event.isoformat(timespec="microseconds"),
                    "first_observed_time": observed.isoformat(timespec="microseconds"),
                    "available_time": available.isoformat(timespec="microseconds"),
                    "assumed_available_time": event.isoformat(timespec="microseconds"),
                    "run_id": tag,
                    "value": tag,
                    "validation": "pass",
                }
                # Every receipt changes value, so later receipts are revisions.
                # Fractional precision avoids the legacy one-second eligibility rule.
                eligible = available if basis == "observed" else (event if not seq else observed)
                records.append((event, seq, eligible, row))
        rng.shuffle(records)
        history = [row for _, _, _, row in records]
        cutoffs = {origin - timedelta(seconds=1)}
        for _, _, eligible, _ in records:
            cutoffs.update((eligible, eligible - tick))
        for cutoff in sorted(cutoffs):
            expected = {}
            for event, seq, eligible, row in records:
                if eligible <= cutoff and (event not in expected or seq > expected[event][0]):
                    expected[event] = (seq, row["run_id"])
            ids = [expected[event][1] for event in sorted(expected)]
            assert [row["run_id"] for row in vintage_as_of(history, cutoff, basis=basis)] == ids
            latest = as_of(history, cutoff, basis=basis)
            assert (latest["run_id"] if latest is not None else None) == (ids[-1] if ids else None)
