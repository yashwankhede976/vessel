"""Serializers for the market-pressure endpoint (v1)."""
from rest_framework import serializers
from apps.api.fields import FiniteFloatField


class MarketPressureRequestSerializer(serializers.Serializer):
    """Signals for the Freight Market Pressure Index. All optional; any omitted
    signal is excluded from the weighting (never fabricated)."""

    vessel_supply = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    cargo_demand = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    freight_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    port_congestion = FiniteFloatField(
        required=False, min_value=0.0, max_value=100.0, allow_null=True
    )
    ton_mile_demand = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    bunker = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    seasonality = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
