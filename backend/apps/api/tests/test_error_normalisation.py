"""Validation errors keep their field path and code, including nested ones."""
from django.test import SimpleTestCase
from rest_framework import serializers
from rest_framework.test import APITestCase

from apps.api.exceptions import _normalize_errors


class Inner(serializers.Serializer):
    pct = serializers.FloatField(max_value=10)


class Outer(serializers.Serializer):
    name = serializers.CharField()
    scenario = Inner(required=False)


class NormalizeTests(SimpleTestCase):
    def _errors(self, payload):
        s = Outer(data=payload)
        self.assertFalse(s.is_valid())
        return _normalize_errors(s.errors)

    def test_flat_field_error(self):
        (err,) = self._errors({"scenario": {"pct": 1}})
        self.assertEqual((err["field"], err["code"]), ("name", "required"))

    def test_nested_error_gets_a_dotted_path_and_its_real_code(self):
        errs = self._errors({"name": "x", "scenario": {"pct": 99}})
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["field"], "scenario.pct")
        self.assertEqual(errs[0]["code"], "max_value")
        self.assertNotIn("ErrorDetail", errs[0]["detail"])  # no Python repr leaks

    def test_non_dict_nested_value_is_reported_at_the_parent(self):
        (err,) = self._errors({"name": "x", "scenario": "boom"})
        self.assertEqual(err["field"], "scenario")
        self.assertNotIn("ErrorDetail", err["detail"])

    def test_non_field_errors_are_not_given_a_field_name(self):
        errs = _normalize_errors({"non_field_errors": ["bad combo"]})
        self.assertNotIn("field", errs[0])


class DecisionNestedErrorApiTests(APITestCase):
    def test_scenario_error_names_the_nested_field(self):
        from datetime import date, timedelta

        d = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731
        resp = self.client.post("/api/v1/decision/", {
            "commodity": "Coal", "cargo_quantity": "1000", "origin": "A", "destination": "B",
            "laycan_start": d(20), "laycan_end": d(30),
            "scenario": {"freight_change_pct": -200, "congestion_score": 150},
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        fields = {e.get("field"): e["code"] for e in resp.json()["errors"]}
        self.assertEqual(fields["scenario.freight_change_pct"], "min_value")
        self.assertEqual(fields["scenario.congestion_score"], "max_value")
        self.assertNotIn("ErrorDetail", resp.content.decode())
