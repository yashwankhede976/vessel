"""The alert sweep feeds the detectors with stored data (D27)."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.alerts.models import Alert, AlertType
from apps.alerts.services.sweep import sweep_alerts
from apps.catalog.models import FreightObservation, Origin, Port, Route


def _obs(route, days_ago, rate):
    return FreightObservation.objects.create(
        route=route, observed_on=timezone.localdate() - timedelta(days=days_ago),
        rate_per_tonne=Decimal(rate), currency="USD", rate_type="spot", source="test",
    )


class FreightMoveSweepTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        origin = Origin.objects.create(name="Australia", country="Australia")
        cls.port = Port.objects.get_or_create(
            name="Paradip", country="India",
            defaults={"latitude": Decimal("20.26"), "longitude": Decimal("86.67")},
        )[0]
        cls.route = Route.objects.create(origin=origin, destination_port=cls.port)

    def _sweep(self):
        # Congestion needs live traffic data; isolate the freight check here.
        with mock.patch("apps.alerts.services.sweep.score_port_congestion",
                        return_value=SimpleNamespace(congestion_score=None)):
            return sweep_alerts(notify=False)

    def test_a_real_observed_rise_raises_an_alert(self):
        _obs(self.route, 8, "22.00")   # reference ~a week earlier
        _obs(self.route, 0, "25.00")   # +13.6%
        stats = self._sweep()
        alert = Alert.objects.get(alert_type=AlertType.FREIGHT_INCREASE)
        self.assertIn("Australia", alert.entity)
        self.assertEqual(stats["raised"], 1)
        self.assertEqual(stats["errors"], 0)

    def test_a_fall_raises_a_decrease_alert(self):
        _obs(self.route, 9, "25.00")
        _obs(self.route, 1, "21.00")
        self._sweep()
        self.assertTrue(Alert.objects.filter(alert_type=AlertType.FREIGHT_DECREASE).exists())

    def test_a_small_move_raises_nothing(self):
        _obs(self.route, 8, "22.00")
        _obs(self.route, 0, "22.50")  # +2.3% < 5% threshold
        self.assertEqual(self._sweep()["raised"], 0)
        self.assertFalse(Alert.objects.exists())

    def test_a_single_observation_cannot_make_a_move(self):
        _obs(self.route, 0, "30.00")
        self._sweep()
        self.assertFalse(Alert.objects.exists())

    def test_a_too_old_reference_is_not_used(self):
        _obs(self.route, 60, "10.00")
        _obs(self.route, 0, "30.00")
        self._sweep()
        self.assertFalse(Alert.objects.exists())

    def test_rerunning_does_not_duplicate_alerts(self):
        _obs(self.route, 8, "22.00")
        _obs(self.route, 0, "25.00")
        self._sweep()
        self._sweep()
        self.assertEqual(Alert.objects.filter(alert_type=AlertType.FREIGHT_INCREASE).count(), 1)


class CongestionSweepTests(TestCase):
    def test_high_congestion_on_an_east_coast_port_raises_an_alert(self):
        port = Port.objects.get(name="Paradip")
        with mock.patch("apps.alerts.services.sweep.score_port_congestion",
                        return_value=SimpleNamespace(congestion_score=82.0)):
            stats = sweep_alerts(notify=False)
        alert = Alert.objects.filter(alert_type=AlertType.CONGESTION_INCREASE, entity="Paradip").get()
        self.assertEqual(alert.severity, "critical")  # >= 75
        self.assertGreaterEqual(stats["raised"], 1)
        self.assertEqual(alert.port_id, port.id)

    def test_one_failing_check_does_not_stop_the_sweep(self):
        calls = {"n": 0}

        def flaky(port):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("bad signal")
            return SimpleNamespace(congestion_score=90.0)

        with mock.patch("apps.alerts.services.sweep.score_port_congestion", side_effect=flaky):
            stats = sweep_alerts(notify=False)
        self.assertEqual(stats["errors"], 1)
        self.assertGreaterEqual(stats["raised"], 1)  # later ports were still evaluated

    def test_unknown_congestion_is_skipped_not_invented(self):
        with mock.patch("apps.alerts.services.sweep.score_port_congestion",
                        return_value=SimpleNamespace(congestion_score=None)):
            sweep_alerts(notify=False)
        self.assertFalse(Alert.objects.filter(alert_type=AlertType.CONGESTION_INCREASE).exists())


class EvaluateAlertsCommandTests(TestCase):
    def test_command_reports_counts(self):
        out = StringIO()
        with mock.patch("apps.alerts.services.sweep.score_port_congestion",
                        return_value=SimpleNamespace(congestion_score=None)):
            call_command("evaluate_alerts", "--no-notify", stdout=out)
        self.assertIn("Alert sweep: checked=", out.getvalue())
