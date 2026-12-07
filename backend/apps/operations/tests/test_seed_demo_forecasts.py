"""SYNTHETIC demo data: opt-in, labelled, idempotent, flagged downstream (D15)."""
import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.catalog.models import FreightObservation, Origin, Port, Route, Vessel
from apps.operations.management.commands.seed_demo_forecasts import (
    FORECAST_MODEL, MAX_DRIFT, OBSERVATION_SOURCE, base_rate, lane_drift,
)
from apps.operations.models import FreightForecast


def _port():
    return Port.objects.get_or_create(
        name="Paradip", country="India",
        defaults={"latitude": Decimal("20.26"), "longitude": Decimal("86.67")},
    )[0]


class SeedDemoForecastsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.port = _port()
        cls.aus = Route.objects.create(
            origin=Origin.objects.create(name="Australia", country="Australia"),
            destination_port=cls.port, distance_nm=Decimal("6500"))
        cls.idn = Route.objects.create(
            origin=Origin.objects.create(name="Indonesia", country="Indonesia"),
            destination_port=cls.port, distance_nm=Decimal("3100"))
        cls.no_distance = Route.objects.create(
            origin=Origin.objects.create(name="Nowhere", country="X"),
            destination_port=cls.port)

    def _seed(self):
        call_command("seed_demo_forecasts", "--synthetic", stdout=StringIO())

    def test_refuses_to_run_without_the_explicit_flag(self):
        with self.assertRaisesRegex(CommandError, "--synthetic"):
            call_command("seed_demo_forecasts")
        self.assertFalse(FreightObservation.objects.exists())
        self.assertFalse(FreightForecast.objects.exists())

    def test_every_row_is_labelled_synthetic(self):
        self._seed()
        self.assertTrue(FreightObservation.objects.exists())
        for o in FreightObservation.objects.all():
            self.assertEqual(o.source, OBSERVATION_SOURCE)
            self.assertTrue(o.is_estimated)
            self.assertEqual(o.rate_type, "estimate")
        for f in FreightForecast.objects.all():
            self.assertEqual(f.model_name, FORECAST_MODEL)

    def test_routes_without_a_distance_are_skipped(self):
        self._seed()
        self.assertFalse(FreightObservation.objects.filter(route=self.no_distance).exists())

    def test_rates_scale_with_distance(self):
        self._seed()
        far = FreightObservation.objects.filter(route=self.aus).order_by("-observed_on").first()
        near = FreightObservation.objects.filter(route=self.idn).order_by("-observed_on").first()
        self.assertGreater(far.rate_per_tonne, near.rate_per_tonne)
        self.assertEqual(far.rate_per_tonne, base_rate(Decimal("6500")))

    def test_forecasts_have_a_band_and_confidence_for_two_horizons(self):
        self._seed()
        rows = FreightForecast.objects.filter(route=self.aus).order_by("target_date")
        self.assertEqual(rows.count(), 2)
        for f in rows:
            self.assertLess(f.lower_bound, f.predicted_rate_per_tonne)
            self.assertGreater(f.upper_bound, f.predicted_rate_per_tonne)
            self.assertIsNotNone(f.confidence)

    def test_rerunning_is_idempotent(self):
        self._seed()
        first = (FreightObservation.objects.count(), FreightForecast.objects.count())
        self._seed()
        self.assertEqual((FreightObservation.objects.count(), FreightForecast.objects.count()), first)

    def test_clear_removes_only_the_demo_rows(self):
        real = FreightObservation.objects.create(
            route=self.aus, observed_on=timezone.localdate() - timedelta(days=3),
            rate_per_tonne=Decimal("19.00"), currency="USD", rate_type="spot", source="baltic")
        self._seed()
        call_command("seed_demo_forecasts", "--clear", stdout=StringIO())
        self.assertEqual(list(FreightObservation.objects.values_list("pk", flat=True)), [real.pk])
        self.assertFalse(FreightForecast.objects.exists())

    def test_lane_drift_is_stable_and_bounded(self):
        a = lane_drift("Australia", "Paradip")
        self.assertEqual(a, lane_drift("Australia", "Paradip"))
        self.assertLessEqual(abs(a), MAX_DRIFT)
        self.assertNotEqual(a, lane_drift("Indonesia", "Paradip"))


class DecisionFlagsSyntheticDataTests(TestCase):
    """A decision built on demo rows must say so (never pass as a market view)."""

    @classmethod
    def setUpTestData(cls):
        cls.port = _port()
        cls.route = Route.objects.create(
            origin=Origin.objects.create(name="Australia", country="Australia"),
            destination_port=cls.port, distance_nm=Decimal("6500"))
        Vessel.objects.create(
            imo="4200009", name="Demo Pana", vessel_type=Vessel.VesselType.PANAMAX,
            dwt=Decimal("80000"), loa=Decimal("229"), beam=Decimal("32"),
            draft=Decimal("13.5"), speed=Decimal("13"),
            availability_status=Vessel.AvailabilityStatus.OPEN)

    def _decide(self):
        d = lambda n: (timezone.localdate() + timedelta(days=n)).isoformat()  # noqa: E731
        resp = self.client.post("/api/v1/decision/", data=json.dumps({
            "commodity": "Coal", "cargo_quantity": "60000", "origin": "Australia",
            "destination": "Paradip", "laycan_start": d(30), "laycan_end": d(40),
        }), content_type="application/json")
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()["data"]

    def test_decision_on_demo_data_is_flagged_and_lane_specific(self):
        call_command("seed_demo_forecasts", "--synthetic", stdout=StringIO())
        data = self._decide()
        dq = data["data_quality"]
        self.assertTrue(dq["uses_synthetic_data"])
        self.assertTrue(dq["lane_specific"])
        self.assertFalse(dq["uses_planning_defaults"])
        self.assertTrue(any("SYNTHETIC" in n for n in data["explainability"]["negative_factors"]))

    def test_decision_on_real_data_is_not_flagged(self):
        FreightObservation.objects.create(
            route=self.route, observed_on=timezone.localdate() - timedelta(days=1),
            rate_per_tonne=Decimal("21.00"), currency="USD", rate_type="spot", source="baltic")
        data = self._decide()
        self.assertFalse(data["data_quality"]["uses_synthetic_data"])
        self.assertFalse(any("SYNTHETIC" in n for n in data["explainability"]["negative_factors"]))
