"""Regression tests: oversized / non-finite numeric input must yield a JSON 400,
never a 500 or an HTML error page (defects found by API fuzzing)."""
import json

from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.test import APITestCase

from apps.api.fields import BoundedIntegerField, FiniteFloatField
from apps.api.renderers import EnvelopeJSONRenderer

HUGE = "9" * 400  # parses to inf as a float, to a 400-digit int as an integer


class OversizedNumericInputTests(APITestCase):
    def _assert_json_400(self, resp):
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content[:200])
        self.assertIn("application/json", resp["Content-Type"])
        self.assertFalse(resp.json()["success"])

    def test_risk_rejects_infinite_float(self):
        resp = self.client.post(
            reverse("v1:risk:score"), {"expected_demurrage_cost": HUGE}, format="json"
        )
        self._assert_json_400(resp)

    def test_congestion_rejects_infinite_float(self):
        for field in ("historical_traffic", "trend_per_day", "recent_waiting_time_days"):
            with self.subTest(field=field):
                resp = self.client.post(
                    reverse("v1:congestion:forecast"), {field: HUGE}, format="json"
                )
                self._assert_json_400(resp)

    def test_congestion_rejects_enormous_integer(self):
        resp = self.client.post(
            reverse("v1:congestion:forecast"), {"vessels_near_port": HUGE}, format="json"
        )
        self._assert_json_400(resp)

    def test_nan_is_rejected(self):
        resp = self.client.post(
            reverse("v1:risk:score"), {"freight_volatility": "NaN"}, format="json"
        )
        self._assert_json_400(resp)


class BoundedFieldTests(SimpleTestCase):
    def test_float_field_rejects_nan_and_inf(self):
        field = FiniteFloatField()
        for bad in ("NaN", "inf", "-inf", HUGE, 1e300):
            with self.subTest(value=bad):
                with self.assertRaises(DRFValidationError):
                    field.run_validation(bad)

    def test_float_field_accepts_normal_values_and_custom_bounds(self):
        self.assertEqual(FiniteFloatField().run_validation("12.5"), 12.5)
        bounded = FiniteFloatField(min_value=0, max_value=1)
        with self.assertRaises(DRFValidationError):
            bounded.run_validation(2)

    def test_integer_field_default_bound(self):
        field = BoundedIntegerField()
        self.assertEqual(field.run_validation(5), 5)
        with self.assertRaises(DRFValidationError):
            field.run_validation(10**12)


class RendererSafetyTests(SimpleTestCase):
    def test_non_finite_payload_becomes_json_500_envelope(self):
        class _Resp:
            status_code = 200

        out = EnvelopeJSONRenderer().render(
            {"value": float("inf")},
            "application/json",
            {"response": _Resp()},
        )
        body = json.loads(out)
        self.assertFalse(body["success"])
        self.assertEqual(body["errors"][0]["code"], "server_error")
