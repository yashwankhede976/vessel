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


class CurrencyCodeField(serializers.RegexField):
    """ISO-4217-shaped code (three uppercase letters). Input is upper-cased."""

    default_error_messages = {"invalid": "Enter a 3-letter currency code, e.g. USD."}

    def __init__(self, **kwargs):
        super().__init__(r"^[A-Z]{3}$", max_length=3, **kwargs)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = data.strip().upper()
        return super().to_internal_value(data)


class UsdOnlyCurrencyField(serializers.ChoiceField):
    """Currency for endpoints that compute from stored USD data.

    The platform has no FX-rate source, so values derived from stored forecasts
    or the planning default cannot honestly be re-labelled as another currency.
    Only USD is accepted until conversion is implemented with real rates.
    """

    default_error_messages = {
        "invalid_choice": (
            "Only USD is supported: the platform computes from USD data and does "
            "not convert currencies."
        )
    }

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("default", "USD")
        super().__init__(choices=["USD"], **kwargs)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = data.strip().upper()
        return super().to_internal_value(data)
