"""Bounded numeric serializer fields.

DRF's stock FloatField/IntegerField accept arbitrarily large values. A 400-digit
numeric string parses to ``inf`` (float) or an enormous int, and NaN slips past
``min_value``/``max_value`` comparisons. Those values later crash the engines
or the JSON renderer (HTTP 500 / HTML error page).

These subclasses always enforce finite, bounded input. Explicit ``min_value`` /
``max_value`` arguments still win; the defaults only apply when a field omits
them.
"""
from __future__ import annotations

import math

from rest_framework import serializers

#: Largest magnitude accepted for any API float unless a field says otherwise.
DEFAULT_FLOAT_LIMIT = 1e12
#: Largest magnitude accepted for any API integer unless a field says otherwise.
DEFAULT_INT_LIMIT = 10**9


class FiniteFloatField(serializers.FloatField):
    """FloatField that rejects NaN/inf and applies a default magnitude bound."""

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", -DEFAULT_FLOAT_LIMIT)
        kwargs.setdefault("max_value", DEFAULT_FLOAT_LIMIT)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not math.isfinite(value):
            self.fail("invalid")
        return value


class BoundedIntegerField(serializers.IntegerField):
    """IntegerField with a default magnitude bound."""

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", -DEFAULT_INT_LIMIT)
        kwargs.setdefault("max_value", DEFAULT_INT_LIMIT)
        super().__init__(**kwargs)
