"""Serializers for the unified decision endpoint (v1)."""
from decimal import Decimal

from rest_framework import serializers
from apps.api.validators import validate_laycan_window
from apps.api.fields import FiniteFloatField, UsdOnlyCurrencyField


#: Longest accepted free-text name (matches the catalog column widths).
MAX_NAME_LEN = 120
#: Largest single requirement accepted (tonnes). Real dry-bulk programmes sit far below.
MAX_CARGO_TONNES = Decimal("10000000")


class ScenarioSerializer(serializers.Serializer):
    """Stateless what-if overrides. All optional."""

    # Percent change applied to the working freight rate. Bounded so the rate
    # stays positive (-100% would zero it) and a typo cannot overflow.
    freight_change_pct = FiniteFloatField(
        required=False, allow_null=True, min_value=-90.0, max_value=500.0
    )
    congestion_score = FiniteFloatField(
        required=False, min_value=0.0, max_value=100.0, allow_null=True
    )
    vessel_availability = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )


class DecisionRequestSerializer(serializers.Serializer):
    """A chartering requirement for the unified decision endpoint."""

    commodity = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    cargo_quantity = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("1"),
        max_value=MAX_CARGO_TONNES, required=True
    )
    origin = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    destination = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    laycan_start = serializers.DateField(required=True)
    laycan_end = serializers.DateField(required=True)
    required_arrival = serializers.DateField(required=False, allow_null=True)
    currency = UsdOnlyCurrencyField()
    scenario = ScenarioSerializer(required=False)

    def validate(self, attrs):
        return validate_laycan_window(attrs)
