"""Generate SYNTHETIC freight observations and forecasts for demos (opt-in).

A fresh database has no freight data, so every decision falls back to the
planning default and is not lane-specific. For demos and local development this
command writes a small, deterministic, clearly-labelled dataset so the
forecast-driven path (timing, contract choice, alerts) can be exercised.

IT IS NOT MARKET DATA. Every row is labelled at the source:
  FreightObservation.source      = "synthetic-demo", rate_type = estimate,
                                   is_estimated = True
  FreightForecast.model_name     = "SYNTHETIC-DEMO"
and the decision engine flags results built on it (data_quality
.uses_synthetic_data) and adds a negative factor, so it cannot pass as a market
view. The command refuses to run without --synthetic.

Rates scale with route distance; a stable per-lane drift (derived from the lane
name, so runs are reproducible) makes some lanes rise and some fall.

Usage:
    python manage.py seed_demo_forecasts --synthetic
    python manage.py seed_demo_forecasts --clear        # remove only the demo rows
"""
from __future__ import annotations

import hashlib
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import FreightObservation, Route
from apps.operations.models import FreightForecast

OBSERVATION_SOURCE = "synthetic-demo"
FORECAST_MODEL = "SYNTHETIC-DEMO"
FORECAST_VERSION = "demo-1"

# Illustrative only: USD/t = BASE + distance_nm * PER_NM.
BASE_RATE = Decimal("8.00")
PER_NM = Decimal("0.0016")
MAX_DRIFT = Decimal("0.06")      # +/-6% expected move over the horizon
BAND = Decimal("0.08")           # +/-8% forecast band
CENTS = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)


def lane_drift(origin: str, destination: str) -> Decimal:
    """Stable value in [-MAX_DRIFT, +MAX_DRIFT] derived from the lane name."""
    digest = hashlib.sha256(f"{origin}->{destination}".encode()).digest()[0]
    unit = Decimal(digest) / Decimal(255) * 2 - 1  # -1..1
    return (unit * MAX_DRIFT).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def base_rate(distance_nm: Decimal) -> Decimal:
    return _q(BASE_RATE + Decimal(distance_nm) * PER_NM)


class Command(BaseCommand):
    help = "Write clearly-labelled SYNTHETIC freight demo data (opt-in; --clear removes it)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--synthetic", action="store_true",
                            help="Confirm you want SYNTHETIC (not market) data written.")
        parser.add_argument("--clear", action="store_true",
                            help="Delete only the rows this command created, then exit.")

    @staticmethod
    def _clear() -> tuple[int, int]:
        obs, _ = FreightObservation.objects.filter(source=OBSERVATION_SOURCE).delete()
        fc, _ = FreightForecast.objects.filter(model_name=FORECAST_MODEL).delete()
        return obs, fc

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if options["clear"]:
            obs, fc = self._clear()
            self.stdout.write(f"Removed {obs} synthetic observation(s) and {fc} synthetic forecast(s).")
            return
        if not options["synthetic"]:
            raise CommandError(
                "This writes SYNTHETIC demo data, not market data. Re-run with "
                "--synthetic to confirm (or --clear to remove it)."
            )

        self._clear()  # idempotent: always regenerate relative to today
        today = timezone.localdate()
        now = timezone.now()
        routes = Route.objects.exclude(distance_nm__isnull=True).select_related(
            "origin", "destination_port"
        )
        made_obs = made_fc = 0
        for route in routes:
            lane = f"{route.origin.name} -> {route.destination_port.name}"
            rate = base_rate(route.distance_nm)
            drift = lane_drift(route.origin.name, route.destination_port.name)

            # A week-old reference and a current rate: an observed move.
            for days_ago, value in ((8, rate / (1 + drift / 2)), (1, rate)):
                FreightObservation.objects.create(
                    route=route, vessel_type="", observed_on=today - timedelta(days=days_ago),
                    rate_per_tonne=_q(value), currency="USD",
                    rate_type=FreightObservation.RateType.ESTIMATE,
                    source=OBSERVATION_SOURCE, is_estimated=True,
                )
                made_obs += 1

            for days, move, conf, horizon in (
                (7, drift, Decimal("0.60"), FreightForecast.Horizon.SHORT_TERM),
                (14, drift * Decimal("1.6"), Decimal("0.55"), FreightForecast.Horizon.MEDIUM_TERM),
            ):
                mid = rate * (1 + move)
                FreightForecast.objects.create(
                    route=route, vessel_type="", generated_at=now,
                    target_date=today + timedelta(days=days), horizon=horizon,
                    predicted_rate_per_tonne=_q(mid),
                    lower_bound=_q(mid * (1 - BAND)), upper_bound=_q(mid * (1 + BAND)),
                    confidence=conf, currency="USD",
                    model_name=FORECAST_MODEL, model_version=FORECAST_VERSION,
                )
                made_fc += 1
            self.stdout.write(f"  {lane}: {rate} USD/t, drift {drift * 100:+.1f}%")

        self.stdout.write(self.style.WARNING(
            f"Wrote {made_obs} observation(s) and {made_fc} forecast(s). "
            "ALL ARE SYNTHETIC DEMO DATA - not market data."
        ))
