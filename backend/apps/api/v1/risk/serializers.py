"""Serializers for the risk endpoint (v1)."""
from rest_framework import serializers
from apps.api.fields import FiniteFloatField


class RiskRequestSerializer(serializers.Serializer):
    """Risk signals. All optional; any omitted signal stays UNKNOWN (never
    invented) and is excluded from the score."""

    freight_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    port_congestion = FiniteFloatField(
        required=False, min_value=0.0, max_value=100.0, allow_null=True
    )
    weather_risk = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    eta_delay_probability = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    expected_demurrage_cost = FiniteFloatField(
        required=False, min_value=0.0, allow_null=True
    )
    commodity_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    fx_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    geopolitical_risk = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
