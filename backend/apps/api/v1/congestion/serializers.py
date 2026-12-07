"""Serializers for the congestion-forecast endpoint (v1)."""
from rest_framework import serializers
from apps.api.fields import BoundedIntegerField, FiniteFloatField

WEATHER_CHOICES = ["none", "low", "moderate", "high", "severe"]


class CongestionForecastRequestSerializer(serializers.Serializer):
    """Current-state congestion signals + optional trend, for the 1/3/7/14-day
    forecast. Any omitted signal is excluded (never fabricated)."""

    vessels_near_port = BoundedIntegerField(
        required=False, min_value=0, allow_null=True
    )
    vessels_waiting = BoundedIntegerField(
        required=False, min_value=0, allow_null=True
    )
    historical_traffic = FiniteFloatField(
        required=False, min_value=0.0, allow_null=True
    )
    expected_arrivals = BoundedIntegerField(
        required=False, min_value=0, allow_null=True
    )
    throughput_utilization = FiniteFloatField(
        required=False, min_value=0.0, max_value=1.0, allow_null=True
    )
    weather_warning = serializers.ChoiceField(
        choices=WEATHER_CHOICES, required=False, allow_null=True
    )
    recent_waiting_time_days = FiniteFloatField(
        required=False, min_value=0.0, allow_null=True
    )
    # Recent per-day change in the congestion score (positive = worsening).
    trend_per_day = FiniteFloatField(required=False, allow_null=True)
