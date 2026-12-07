"""Boundary and rejection behaviour of the shared record validators (D33)."""
from datetime import datetime, timedelta, timezone

import pytest

from apps.ingestion.exceptions import ValidationError
from apps.ingestion.validators import (
    no_future_timestamp,
    non_negative,
    numeric_range,
    one_of,
    valid_coordinates,
    valid_date_order,
    valid_freight_rate,
    valid_vessel_dimensions,
)


def test_numeric_range_bounds_are_inclusive():
    v = numeric_range("x", minimum=0, maximum=10)
    assert v({"x": 0}) == {"x": 0} and v({"x": "10"}) == {"x": "10"}
    for bad in (-0.01, 10.01):
        with pytest.raises(ValidationError):
            v({"x": bad})


def test_numeric_range_rejects_non_numbers_and_honours_allow_none():
    with pytest.raises(ValidationError, match="not numeric"):
        numeric_range("x")({"x": "abc"})
    assert numeric_range("x")({"x": None}) == {"x": None}
    with pytest.raises(ValidationError, match="must not be null"):
        numeric_range("x", allow_none=False)({"x": None})


def test_one_of():
    v = one_of("status", ["open", "fixed"])
    assert v({"status": "open"})
    assert v({"status": None})  # allowed by default
    with pytest.raises(ValidationError):
        v({"status": "sunk"})
    with pytest.raises(ValidationError):
        one_of("status", ["open"], allow_none=False)({"status": None})


def test_coordinates_reject_impossible_values():
    v = valid_coordinates()
    assert v({"latitude": 20.26, "longitude": 86.67})
    assert v({"latitude": -90, "longitude": 180})  # edges are valid
    for rec in ({"latitude": 90.1, "longitude": 0}, {"latitude": 0, "longitude": -180.1},
                {"latitude": "north", "longitude": 0}):
        with pytest.raises(ValidationError):
            v(rec)
    with pytest.raises(ValidationError, match="must not be null"):
        valid_coordinates(allow_none=False)({"latitude": None, "longitude": 1})


def test_non_negative():
    v = non_negative("qty", "dist")
    assert v({"qty": 0, "dist": "5"})
    with pytest.raises(ValidationError, match="must not be negative"):
        v({"qty": -1, "dist": 1})
    with pytest.raises(ValidationError, match="not numeric"):
        v({"qty": "x", "dist": 1})
    with pytest.raises(ValidationError):
        non_negative("qty", allow_none=False)({"qty": None})


def test_future_timestamps_are_rejected_beyond_the_skew():
    now = datetime.now(timezone.utc)
    v = no_future_timestamp("ts", skew_seconds=3600)
    assert v({"ts": now - timedelta(days=1)})
    assert v({"ts": now + timedelta(minutes=30)})          # inside the 1h skew
    assert v({"ts": (now - timedelta(days=1)).replace(tzinfo=None)})  # naive treated as UTC
    with pytest.raises(ValidationError, match="in the future"):
        v({"ts": now + timedelta(hours=3)})
    with pytest.raises(ValidationError, match="not a valid date"):
        v({"ts": "not-a-date"})
    assert v({"ts": None})
    with pytest.raises(ValidationError):
        no_future_timestamp("ts", allow_none=False)({"ts": None})


def test_date_order():
    v = valid_date_order("start", "end")
    assert v({"start": "2026-01-01", "end": "2026-01-02"})
    assert v({"start": "2026-01-01"})  # one side missing -> nothing to compare
    with pytest.raises(ValidationError, match="must not be after"):
        v({"start": "2026-02-01", "end": "2026-01-01"})


def test_vessel_dimensions_are_bounded():
    v = valid_vessel_dimensions()
    assert v({"loa": 229, "beam": 32, "draft": 14.4, "dwt": 82000})
    for field, bad in (("loa", 0), ("loa", 401), ("beam", 71), ("draft", 0.4), ("dwt", 500001), ("dwt", "x")):
        with pytest.raises(ValidationError):
            v({"loa": 200, "beam": 30, "draft": 12, "dwt": 50000, field: bad})
    with pytest.raises(ValidationError):
        valid_vessel_dimensions(allow_none=False)({"loa": 200})


def test_freight_rate_ceiling():
    v = valid_freight_rate()
    assert v({"rate_per_tonne": 22}) and v({"rate_per_tonne": 1000})
    for bad in (-1, 1000.01):
        with pytest.raises(ValidationError):
            v({"rate_per_tonne": bad})
