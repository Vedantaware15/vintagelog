import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from vintagelog import quality
from vintagelog.store import Store


@pytest.mark.parametrize(
    "field", ["series", "event_time", "first_observed_time", "backfill", "value", "validation"]
)
def test_quality_names_incomplete_observation(tmp_path: Path, field: str) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    row = {
        "series": "example",
        "event_time": now.isoformat(),
        "first_observed_time": now.isoformat(),
        "value": 1,
        "backfill": False,
        "validation": "ok",
    }
    del row[field]
    path = tmp_path / "obs" / "example" / "2026.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match=rf"2026\.jsonl.*{field}"):
        quality.report(Store(tmp_path), now)
