"""API tests for the unified decision endpoint.

Exercises the full flow: cargo input -> forecast -> vessel -> port -> cost ->
contract -> recommendation, plus explainability, scenario overrides, and
validation.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import FreightObservation, Origin, Port, Route, Vessel
from apps.operations.models import FreightForecast


def _day(offset: int) -> str:
    """ISO date `offset` days from today (tests must not depend on the calendar)."""
    return (timezone.localdate() + timedelta(days=offset)).isoformat()


class DecisionApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.origin, _ = Origin.objects.get_or_create(
            name="Australia", defaults={"country": "Australia"}
        )
        # Paradip is seeded by a migration; reuse it.
        cls.port, _ = Port.objects.get_or_create(
            name="Paradip", country="India",
            defaults={"latitude": Decimal("20.26"), "longitude": Decimal("86.67")},
        )
        cls.route, _ = Route.objects.get_or_create(
            origin=cls.origin, destination_port=cls.port,
            defaults={"distance_nm": Decimal("6500")},
        )
        # A compatible open panamax (draft comfortably within any port limit).
        cls.vessel = Vessel.objects.create(
            imo="4200001", name="Pana Fit", vessel_type=Vessel.VesselType.PANAMAX,
            dwt=Decimal("80000"), loa=Decimal("229"), beam=Decimal("32"),
            draft=Decimal("13.5"), speed=Decimal("13.0"),
            availability_status=Vessel.AvailabilityStatus.OPEN,
        )
        # A stored freight forecast so the forecast band + model version populate.
        FreightForecast.objects.create(
            route=cls.route, vessel_type=Vessel.VesselType.PANAMAX,
            generated_at=timezone.now(), target_date=date.today() + timedelta(days=10),
            horizon=FreightForecast.Horizon.SHORT_TERM,
            predicted_rate_per_tonne=Decimal("22.00"),
            lower_bound=Decimal("20.00"), upper_bound=Decimal("24.00"),
            confidence=Decimal("0.80"), model_name="freight_gbm_xgboost",
            model_version="0.2.0",
        )

    def _url(self):
        return reverse("v1:decision:evaluate")

    def _body(self, **over):
        body = {
            "commodity": "Coal", "cargo_quantity": "75000",
            "origin": "Australia", "destination": "Paradip",
            "laycan_start": _day(20), "laycan_end": _day(30),
            "required_arrival": _day(40),
        }
        body.update(over)
        return body

    def test_full_flow_returns_all_sections(self):
        resp = self.client.post(self._url(), self._body(), format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        body = resp.json()
        self.assertTrue(body["success"])
        data = body["data"]
        for section in (
            "market", "freight_forecast", "recommended_vessel", "compatibility",
            "congestion", "eta", "demurrage", "total_landed_cost",
            "recommended_contract", "risk", "timing_decision", "expected_savings",
            "confidence", "explainability",
        ):
            self.assertIn(section, data)
        # A vessel was recommended and the timing decision is one of the four.
        self.assertEqual(data["recommended_vessel"]["vessel_name"], "Pana Fit")
        self.assertIn(data["timing_decision"], ["FIX_NOW", "WAIT", "PARTIAL_FIX", "MONITOR"])

    def test_explainability_present(self):
        data = self.client.post(self._url(), self._body(), format="json").json()["data"]
        ex = data["explainability"]
        for f in ("reasons", "positive_factors", "negative_factors", "model_version", "data_freshness"):
            self.assertIn(f, ex)
        self.assertTrue(len(ex["reasons"]) > 0)
        # Freight model version flows through from the stored forecast.
        self.assertEqual(ex["model_version"]["freight_model_version"], "0.2.0")

    def test_forecast_band_from_stored_forecast(self):
        data = self.client.post(self._url(), self._body(), format="json").json()["data"]
        band = data["freight_forecast"]["band"]
        self.assertEqual(band["mid"], "22.00")
        self.assertEqual(data["freight_forecast"]["source"], "FreightForecast")

    def test_scenario_freight_change_shifts_working_rate(self):
        base = self.client.post(self._url(), self._body(), format="json").json()["data"]
        scen = self.client.post(
            self._url(), self._body(scenario={"freight_change_pct": 10}), format="json"
        ).json()["data"]
        # +10% on the 22.00 working rate -> 24.20.
        self.assertEqual(scen["freight_forecast"]["working_rate"], "24.20")
        self.assertNotEqual(base["freight_forecast"]["working_rate"], scen["freight_forecast"]["working_rate"])
        self.assertEqual(scen["scenario"]["freight_change_pct"], 10)

    def test_scenario_congestion_tightens_market(self):
        scen = self.client.post(
            self._url(), self._body(scenario={"congestion_score": 90}), format="json"
        ).json()["data"]
        self.assertEqual(scen["congestion"]["score"], 90.0)

    def test_bad_laycan_returns_400(self):
        resp = self.client.post(
            self._url(), self._body(laycan_start=_day(30), laycan_end=_day(20)),
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.json()["success"])

    def test_zero_cargo_returns_400(self):
        resp = self.client.post(self._url(), self._body(cargo_quantity="0"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_lane_freight_band_fallback_when_type_mismatch(self):
        """Regression: a forecast for a DIFFERENT vessel type than the one
        recommended must still populate the band + a non-zero total cost via the
        lane-wide fallback (was silently dropping to the planning default)."""
        # The only forecast in setUp is panamax and the recommended open vessel
        # is the panamax "Pana Fit" — add a capesize-only forecast lane check by
        # recommending against a fresh lane where the forecast type differs.
        # Here: delete the panamax forecast and add a kamsarmax one; the
        # recommended vessel is still panamax, so only the lane fallback can
        # supply the band.
        FreightForecast.objects.all().delete()
        FreightForecast.objects.create(
            route=self.route, vessel_type=Vessel.VesselType.KAMSARMAX,
            generated_at=timezone.now(), target_date=date.today() + timedelta(days=10),
            horizon=FreightForecast.Horizon.SHORT_TERM,
            predicted_rate_per_tonne=Decimal("16.50"),
            lower_bound=Decimal("15.00"), upper_bound=Decimal("18.00"),
            confidence=Decimal("0.78"), model_name="freight_gbm_xgboost",
            model_version="0.2.0",
        )
        data = self.client.post(self._url(), self._body(), format="json").json()["data"]
        self.assertEqual(data["freight_forecast"]["source"], "FreightForecast")
        self.assertEqual(data["freight_forecast"]["band"]["mid"], "16.50")
        # Total cost is grounded in the working rate, not zero.
        self.assertNotEqual(data["total_landed_cost"]["amount"], "0.00")


class DecisionScenarioBoundsTests(APITestCase):
    """Out-of-range scenarios must be a clean 400, never a 500 (D3)."""

    # Reuse the fixtures/helpers of DecisionApiTests without re-running its tests.
    setUpTestData = DecisionApiTests.__dict__["setUpTestData"]
    _url = DecisionApiTests._url
    _body = DecisionApiTests._body

    def _post(self, pct):
        return self.client.post(
            self._url(), self._body(scenario={"freight_change_pct": pct}), format="json"
        )

    def test_extreme_negative_change_is_400(self):
        for pct in (-100, -200, -1e6):
            with self.subTest(pct=pct):
                resp = self._post(pct)
                self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("application/json", resp["Content-Type"])

    def test_extreme_positive_change_is_400(self):
        for pct in (501, 1e308):
            with self.subTest(pct=pct):
                self.assertEqual(self._post(pct).status_code, status.HTTP_400_BAD_REQUEST)

    def test_boundary_values_are_accepted_and_rate_stays_positive(self):
        for pct in (-90, 0, 500):
            with self.subTest(pct=pct):
                resp = self._post(pct)
                self.assertEqual(resp.status_code, status.HTTP_200_OK)
                rate = resp.json()["data"]["freight_forecast"]["working_rate"]
                self.assertGreater(Decimal(rate), 0)


class DecisionEngineErrorTranslationTests(APITestCase):
    """Engine input errors must surface as DecisionError, not bubble as 500s."""

    def test_engine_value_errors_become_decision_errors(self):
        from datetime import date as _d
        from unittest import mock

        from apps.decisions.services import decision_engine as de
        from apps.decisions.services.fix_wait import FixWaitError
        from apps.decisions.services.spot_vs_contract import SpotVsContractError

        req = de.DecisionRequest(
            commodity="Coal", cargo_tonnes="1000", origin="A", destination="B",
            laycan_start=_d(2030, 1, 1), laycan_end=_d(2030, 1, 5),
        )
        for exc in (FixWaitError("x"), SpotVsContractError("y"), ArithmeticError("z")):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(de, "_evaluate_decision", side_effect=exc):
                    with self.assertRaises(de.DecisionError):
                        de.evaluate_decision(req)

    def test_non_positive_rate_is_rejected_not_defaulted(self):
        from apps.decisions.services import decision_engine as de

        with self.assertRaises(de.DecisionError):
            de._positive_rate(Decimal("0"))
        self.assertEqual(de._positive_rate(None), de.DEFAULT_SPOT_RATE)
        self.assertEqual(de._positive_rate(Decimal("5")), Decimal("5"))


class DecisionRequestValidationTests(APITestCase):
    """Dates, free text and currency are validated at the boundary (D16/D20/D22)."""

    setUpTestData = DecisionApiTests.__dict__["setUpTestData"]
    _url = DecisionApiTests._url
    _body = DecisionApiTests._body

    def _assert_400_field(self, resp, field):
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.content[:300])
        self.assertTrue(
            any(e.get("field") == field for e in resp.json()["errors"]),
            resp.json()["errors"],
        )

    def test_past_laycan_is_rejected(self):
        resp = self.client.post(
            self._url(), self._body(laycan_start="2020-01-01", laycan_end="2020-01-10"),
            format="json",
        )
        self._assert_400_field(resp, "laycan_end")

    def test_laycan_may_already_be_open_if_it_has_not_closed(self):
        resp = self.client.post(
            self._url(), self._body(laycan_start=_day(-3), laycan_end=_day(5)), format="json"
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_overlong_laycan_window_is_rejected(self):
        resp = self.client.post(
            self._url(), self._body(laycan_start=_day(1), laycan_end=_day(400)), format="json"
        )
        self._assert_400_field(resp, "laycan_end")

    def test_laycan_too_far_ahead_is_rejected(self):
        resp = self.client.post(
            self._url(), self._body(laycan_start=_day(900), laycan_end=_day(910),
                                    required_arrival=_day(920)), format="json"
        )
        self._assert_400_field(resp, "laycan_start")

    def test_arrival_before_laycan_start_is_rejected(self):
        resp = self.client.post(
            self._url(), self._body(required_arrival=_day(1)), format="json"
        )
        self._assert_400_field(resp, "required_arrival")

    def test_overlong_text_is_rejected(self):
        for field in ("commodity", "origin", "destination"):
            with self.subTest(field=field):
                resp = self.client.post(
                    self._url(), self._body(**{field: "A" * 5000}), format="json"
                )
                self._assert_400_field(resp, field)

    def test_absurd_cargo_quantity_is_rejected(self):
        resp = self.client.post(
            self._url(), self._body(cargo_quantity="9999999999.99"), format="json"
        )
        self._assert_400_field(resp, "cargo_quantity")

    def test_non_usd_currency_is_rejected_not_relabelled(self):
        for cur in ("INR", "EUR", "ZZZZZZZZZZZZZZZZ"):
            with self.subTest(currency=cur):
                resp = self.client.post(self._url(), self._body(currency=cur), format="json")
                self._assert_400_field(resp, "currency")

    def test_usd_currency_is_accepted_case_insensitively(self):
        resp = self.client.post(self._url(), self._body(currency="usd"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class DecisionUnknownLaneTests(APITestCase):
    """An unknown lane is a 400, not a 'successful' decision on defaults (D21)."""

    setUpTestData = DecisionApiTests.__dict__["setUpTestData"]
    _url = DecisionApiTests._url
    _body = DecisionApiTests._body

    def test_unknown_destination_lists_valid_ports(self):
        resp = self.client.post(self._url(), self._body(destination="Atlantis"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        detail = resp.json()["errors"][0]["detail"]
        self.assertIn("Unknown destination port 'Atlantis'", detail)
        self.assertIn("Paradip", detail)

    def test_unknown_origin_lists_valid_origins(self):
        resp = self.client.post(self._url(), self._body(origin="Narnia"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        detail = resp.json()["errors"][0]["detail"]
        self.assertIn("Unknown origin 'Narnia'", detail)
        self.assertIn("Australia", detail)

    def test_lookup_is_case_insensitive(self):
        resp = self.client.post(
            self._url(), self._body(origin="australia", destination="PARADIP"), format="json"
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class DecisionGroundingTests(APITestCase):
    """The engine must derive inputs from stored data or report them unknown,
    never invent them (D9/D10/D11/D12/D18/D19)."""

    setUpTestData = DecisionApiTests.__dict__["setUpTestData"]
    _url = DecisionApiTests._url
    _body = DecisionApiTests._body

    def _decide(self, **over):
        resp = self.client.post(self._url(), self._body(**over), format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content[:300])
        return resp.json()["data"]

    def _risk_factor(self, data, name):
        return next(f for f in data["risk"]["factors"] if f["factor"] == name)

    # ---- D18: the band's upper bound is not a 14-day forecast -------------
    def test_band_upper_bound_is_not_treated_as_a_forecast(self):
        data = self._decide()
        # setUp: forecast mid 22.00 with band 20-24. The old code used the 24.00
        # upper bound as the 14-day forecast, i.e. a permanent 'rising' signal.
        self.assertEqual(data["timing"]["expected_move_pct"], 0.0)
        self.assertNotEqual(data["timing_decision"], "FIX_NOW")

    # ---- D10: confidence is the forecast's, not vessel suitability ---------
    def test_confidence_comes_from_the_stored_forecast(self):
        data = self._decide()
        self.assertAlmostEqual(data["confidence"], 0.80, places=2)  # row confidence .80

    def test_confidence_is_unknown_without_a_forecast(self):
        FreightForecast.objects.all().delete()
        data = self._decide()
        self.assertIsNone(data["confidence"])  # was suitability_score/100 (e.g. 1.0)

    # ---- D9: volatility is derived from the band or unknown ---------------
    def test_freight_volatility_is_derived_from_the_forecast_band(self):
        data = self._decide()
        # half-width (24-20)/(2*22) = 0.0909 -> / 0.30 reference = 0.303
        factor = self._risk_factor(data, "freight")
        self.assertTrue(factor["available"])
        self.assertAlmostEqual(factor["raw_value"], 0.303, places=2)
        self.assertEqual(data["data_quality"]["freight_volatility_source"], "forecast_band")

    def test_freight_volatility_stays_unknown_without_a_band(self):
        FreightForecast.objects.update(lower_bound=None, upper_bound=None)
        data = self._decide()
        self.assertIn("freight", data["risk"]["unknown_factors"])
        self.assertIsNone(data["data_quality"]["freight_volatility_source"])

    # ---- D12: planning defaults are reported, not hidden -------------------
    def test_data_quality_flags_planning_defaults(self):
        FreightForecast.objects.all().delete()
        data = self._decide()
        dq = data["data_quality"]
        self.assertTrue(dq["uses_planning_defaults"])
        self.assertFalse(dq["lane_specific"])
        self.assertEqual(dq["freight_source"], "planning_default")
        self.assertTrue(any("planning default" in n for n in data["explainability"]["negative_factors"]))

    def test_data_quality_is_lane_specific_with_a_forecast(self):
        dq = self._decide()["data_quality"]
        self.assertTrue(dq["lane_specific"])
        self.assertFalse(dq["uses_planning_defaults"])

    # ---- observed rate is the 'current' market -----------------------------
    def test_recent_observation_is_used_as_the_current_rate(self):
        FreightObservation.objects.create(
            route=self.route, observed_on=timezone.localdate() - timedelta(days=2),
            rate_per_tonne=Decimal("25.00"), currency="USD", rate_type="spot", source="test",
        )
        data = self._decide()
        self.assertEqual(data["freight_forecast"]["current_rate"], "25.00")
        self.assertTrue(data["freight_forecast"]["current_rate_source"].startswith("FreightObservation"))
        # forecast 22.00 vs observed 25.00 -> a falling market.
        self.assertLess(data["timing"]["expected_move_pct"], 0)

    def test_stale_observation_is_ignored(self):
        FreightObservation.objects.create(
            route=self.route, observed_on=timezone.localdate() - timedelta(days=90),
            rate_per_tonne=Decimal("99.00"), currency="USD", rate_type="spot", source="test",
        )
        self.assertEqual(self._decide()["freight_forecast"]["current_rate"], "22.00")

    # ---- scenarios drive timing and the contract choice --------------------
    def test_rising_scenario_fixes_now(self):
        data = self._decide(scenario={"freight_change_pct": 20})
        self.assertEqual(data["timing_decision"], "FIX_NOW")
        self.assertEqual(data["recommended_contract"]["assumed_market_move"], 0.2)

    def test_steeply_falling_scenario_waits_and_prefers_spot(self):
        data = self._decide(scenario={"freight_change_pct": -30})
        self.assertEqual(data["timing_decision"], "WAIT")
        self.assertEqual(data["recommended_contract"]["recommended_strategy"], "SPOT")

    # ---- D19: deadline wins even without data ------------------------------
    def test_urgent_deadline_fixes_even_with_no_forecast(self):
        FreightForecast.objects.all().delete()
        data = self._decide(laycan_start=_day(1), laycan_end=_day(3), required_arrival=_day(3))
        self.assertEqual(data["timing_decision"], "FIX_NOW")

    # ---- D11: say what the cost covers -------------------------------------
    def test_cost_basis_lists_what_was_not_provided(self):
        data = self._decide()
        basis = data["total_landed_cost_basis"]
        self.assertIn("freight_cost", basis["included"])
        self.assertIn("bunker_cost", basis["not_provided"])
        self.assertFalse(basis["complete"])
        self.assertIn("Excludes commodity price", basis["scope"])
        self.assertTrue(any("Not provided" in n for n in data["notes"]))
