"""Serializers for the recommendations domain API (v1)."""
from decimal import Decimal

from rest_framework import serializers

from apps.api.validators import validate_laycan_window
from apps.api.fields import UsdOnlyCurrencyField


MAX_NAME_LEN = 120
MAX_CARGO_TONNES = Decimal("10000000")


class VesselRecommendationRequestSerializer(serializers.Serializer):
    """Validates the body of POST /recommendations/vessels/.

    A chartering requirement: where the cargo comes from and goes to, how much,
    of what, and the delivery (laycan) window.
    """

    origin = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    destination = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    cargo_tonnes = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("1"),
        max_value=MAX_CARGO_TONNES, required=True
    )
    commodity = serializers.CharField(required=True, max_length=MAX_NAME_LEN)
    laycan_start = serializers.DateField(required=True)
    laycan_end = serializers.DateField(required=True)

    # Optional overrides.
    currency = UsdOnlyCurrencyField()
    bunker_price_per_tonne = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0"),
        required=False, allow_null=True,
    )
    # Restrict candidates to currently open/available vessels (default: True).
    only_available = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        return validate_laycan_window(attrs)
