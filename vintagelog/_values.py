"""Typed comparison of stored observation values and states."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

#: Fields that together make up the stored state of an observation. Two receipts with the same
#: state confirm each other; any difference is a new state that queries must return.
STATE_FIELDS = ("value", "validation", "value_norm", "unit_norm", "issues")

_SCALARS = (str, int, bool, type(None))


def same_value(a: Any, b: Any) -> bool:
    """Return whether two JSON values are the same value of the same type.

    Python's ``==`` treats ``True``, ``1`` and ``1.0`` as equal. A provider that changes the
    JSON type of a value has changed what it published, so these compare as different here.
    """
    if type(a) is not type(b):
        return False
    if isinstance(a, _SCALARS):
        return bool(a == b)
    return _canonical(a) == _canonical(b)


def same_state(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Return whether two observation rows carry the same value, normalisation and validation."""
    return all(same_value(_state_field(a, k), _state_field(b, k)) for k in STATE_FIELDS)


def _state_field(row: Mapping[str, Any], key: str) -> Any:
    value = row.get(key)
    if key == "issues":
        return list(value or [])
    return value


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=repr)
