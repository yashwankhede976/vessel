"""Shared request validators for the chartering APIs."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from django.utils import timezone
from rest_framework import serializers

#: A laycan (delivery window) is typically days to a few weeks wide.
MAX_LAYCAN_SPAN_DAYS = 90
#: Planning horizon: laycan may start at most this far ahead.
MAX_LAYCAN_LEAD_DAYS = 730


def validate_laycan_window(attrs: dict, *, today: Optional[date] = None) -> dict:
    """Validate laycan_start / laycan_end / required_arrival consistency.

    Rules:
      * laycan_end >= laycan_start
      * laycan_end must not be in the past (a window that already closed cannot
        be chartered against)
      * laycan span <= MAX_LAYCAN_SPAN_DAYS
      * laycan_start <= today + MAX_LAYCAN_LEAD_DAYS
      * required_arrival (if given) must not precede laycan_start

    Raises serializers.ValidationError keyed by field. Returns attrs unchanged.
    """
    today = today or timezone.localdate()
    start, end = attrs["laycan_start"], attrs["laycan_end"]
    errors: dict[str, str] = {}

    if end < start:
        errors["laycan_end"] = "laycan_end cannot be before laycan_start."
    else:
        if end < today:
            errors["laycan_end"] = "laycan_end is in the past."
        if (end - start).days > MAX_LAYCAN_SPAN_DAYS:
            errors["laycan_end"] = (
                f"Laycan window cannot exceed {MAX_LAYCAN_SPAN_DAYS} days."
            )
    if start > today + timedelta(days=MAX_LAYCAN_LEAD_DAYS):
        errors["laycan_start"] = (
            f"laycan_start is more than {MAX_LAYCAN_LEAD_DAYS} days ahead."
        )

    arrival = attrs.get("required_arrival")
    if arrival is not None and arrival < start:
        errors["required_arrival"] = "required_arrival cannot be before laycan_start."

    if errors:
        raise serializers.ValidationError(errors)
    return attrs
