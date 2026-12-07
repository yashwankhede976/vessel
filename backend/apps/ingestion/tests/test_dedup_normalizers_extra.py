"""Dedup iterator and normalizer error paths (D33)."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from apps.ingestion.dedup import dedupe, iter_unique
from apps.ingestion.exceptions import NormalizationError
from apps.ingestion.normalizers import to_date, to_datetime, to_decimal


def test_iter_unique_is_lazy_and_keeps_the_first_occurrence():
    recs = [{"k": 1, "v": "a"}, {"k": 2, "v": "b"}, {"k": 1, "v": "c"}]
    it = iter_unique(recs, lambda r: (r["k"],))
    assert next(it)["v"] == "a"
    assert [r["v"] for r in it] == ["b"]


def test_dedupe_counts_duplicates():
    unique, dups = dedupe([{"k": 1}, {"k": 1}, {"k": 2}], lambda r: (r["k"],))
    assert len(unique) == 2 and dups == 1


def test_to_decimal_converts_blanks_to_none_and_rejects_garbage():
    out = to_decimal("a", "b")({"a": "1.50", "b": ""})
    assert out == {"a": Decimal("1.50"), "b": None}
    with pytest.raises(NormalizationError):
        to_decimal("a")({"a": "n/a"})


def test_to_date_parses_iso_and_rejects_garbage():
    assert to_date("d")({"d": "2026-12-20"})["d"] == date(2026, 12, 20)
    assert to_date("d")({"d": date(2026, 1, 1)})["d"] == date(2026, 1, 1)
    assert to_date("d")({"d": ""})["d"] == ""  # blanks are left for validators
    with pytest.raises(NormalizationError):
        to_date("d")({"d": "20/12/2026 noon"})


def test_to_datetime_parses_iso_and_rejects_garbage():
    assert to_datetime("t")({"t": "2026-12-20T10:30:00+00:00"})["t"].hour == 10
    assert isinstance(to_datetime("t")({"t": datetime(2026, 1, 1)})["t"], datetime)
    with pytest.raises(NormalizationError):
        to_datetime("t")({"t": "yesterday"})
