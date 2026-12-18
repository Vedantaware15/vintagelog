from dataclasses import replace
from datetime import timedelta

import pytest

from tests.fixtures import make_treasury_source


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("terms_url", "ftp://example.org/terms", r"terms_url must be a valid HTTP\(S\) URL"),
        ("attribution", "", "attribution must be non-empty"),
        ("attribution", " \t ", "attribution must be non-empty"),
        ("cadence", "invalid", "cadence must be one of"),
        ("series", (), "must declare at least one series"),
        ("stale_after", timedelta(seconds=-1), "stale_after must be non-negative"),
        ("source_stale_after", timedelta(seconds=-1), "source_stale_after must be non-negative"),
        *[
            (field, value, f"{field} must be a positive integer")
            for field in ("max_pages", "backfill_max_pages")
            for value in (0, -1, True, 1.5)
        ],
    ],
)
def test_invalid_source_field(field, value, message):
    source = make_treasury_source()
    with pytest.raises(ValueError, match=message):
        replace(source, **{field: value})
