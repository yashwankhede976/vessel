"""Serializers for the contract-strategy endpoints (v1)."""
from decimal import Decimal

from rest_framework import serializers
from apps.api.fields import CurrencyCodeField, FiniteFloatField


class SpotVsContractRequestSerializer(serializers.Serializer):
    """Inputs to compare SPOT / SHORT_TERM / MEDIUM_TERM / MULTI_VOYAGE."""

    spot_freight_per_tonne = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0"), required=True
    )
    cargo_tonnes = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("1"), required=True
    )
    freight_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    base_demurrage_cost = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"),
        required=False, allow_null=True,
    )
    non_freight_cost = serializers.DecimalField(
        max_digits=16, decimal_places=2, min_value=Decimal("0"),
        required=False, allow_null=True,
    )
    congestion_score = FiniteFloatField(
        required=False, min_value=0.0, max_value=100.0, allow_null=True
    )
    currency = CurrencyCodeField(required=False, default="USD")
    # Expected market move until shipment as a fraction (-0.05 = -5%). Omit when
    # there is no forecast: the comparison then assumes flat rates and says so.
    expected_market_move_pct = FiniteFloatField(
        required=False, min_value=-0.9, max_value=5.0, allow_null=True
    )


class ContractPortfolioRequestSerializer(serializers.Serializer):
    """Inputs to build a diversified contract portfolio for a multi-month need."""

    total_tonnes = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("1"), required=True
    )
    spot_freight_per_tonne = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0"), required=True
    )
    market_pressure_index = FiniteFloatField(
        required=False, min_value=0.0, max_value=100.0, allow_null=True
    )
    freight_volatility = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    currency = CurrencyCodeField(required=False, default="USD")
