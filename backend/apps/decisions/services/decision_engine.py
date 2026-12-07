"""Unified decision engine (composition, explainability, scenarios).

This is the intelligent decision layer: it COMPOSES the existing domain engines
into a single answer for a chartering requirement. It writes NO new business
logic — every number comes from an existing engine:

    recommend_vessels (decisions.services.recommendations)
        -> per-vessel compatibility + congestion + ETA + demurrage + voyage
           economics + suitability ranking (which itself reuses the catalog /
           operations engines)
    market pressure (decisions.services.market_pressure)
    freight inputs   (latest FreightObservation + FreightForecast rows by horizon;
                      band-derived volatility; unknown stays unknown)
    spot vs contract (decisions.services.spot_vs_contract)
    unified risk     (decisions.services.risk_engine)
    fix / wait       (decisions.services.fix_wait)
    landed cost      (decisions.services.landed_cost)

It returns freight forecast, recommended vessel, vessel-port compatibility,
congestion, ETA, demurrage, total landed cost, recommended contract, risk score,
the FIX_NOW/WAIT/PARTIAL_FIX/MONITOR timing decision, expected savings, and
confidence — plus an explainability block (reasons / positive_factors /
negative_factors / model_version / data_freshness).

Scenario support (freight %, congestion, vessel availability) adjusts the
downstream timing/contract/risk inputs only; it NEVER mutates stored data — a
scenario is a stateless what-if computed from the same real base.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from django.db.models import Max
from django.utils import timezone

from apps.catalog.models import FreightObservation, Origin, Port, Vessel
from apps.operations.models import FreightForecast

from .recommendations import (
    RecommendationError,
    RecommendationRequest,
    RecommendationResult,
    _resolve_route,
    recommend_vessels,
)
from .market_pressure import (
    MarketPressureError,
    MarketPressureInput,
    compute_market_pressure,
)
from .spot_vs_contract import (
    SpotVsContractError,
    SpotVsContractInput,
    compare_strategies,
)
from .risk_engine import RiskInput, score_risk
from .fix_wait import FixWaitError, FixWaitInput, decide_fix_wait
from .voyage_economics import (
    VoyageEconomicsError,
    VoyageEconomicsInput,
    compute_voyage_economics,
)

DEFAULT_CURRENCY = "USD"

# Documented planning defaults used only when the stored data does not supply a
# value (e.g. no freight forecast for the lane). These are transparent
# assumptions, clearly surfaced in the explainability block — never presented as
# observed market data.
DEFAULT_SPOT_RATE = Decimal("22")          # USD/t planning spot rate

# A stored observation older than this is not "current" any more.
OBSERVATION_MAX_AGE_DAYS = 30

# Forecast rows are matched to the timing engine's horizons by how many days
# after generation they target: (min_days, max_days) inclusive.
HORIZON_WINDOWS = {"7d": (4, 10), "14d": (11, 20), "30d": (21, 45)}

# Freight volatility is derived from the stored forecast band, never assumed.
# Half-width of the band as a share of the mid rate; at/above this reference the
# volatility signal saturates at 1.0 (very uncertain). 30% is a planning
# reference, not a market statistic.
REF_BAND_HALF_WIDTH = Decimal("0.30")


class DecisionError(ValueError):
    """Raised for invalid decision requests."""


@dataclass
class ScenarioOverrides:
    """Stateless what-if adjustments (never mutate stored data)."""

    freight_change_pct: Optional[float] = None       # e.g. +10 => +10% on freight
    congestion_score: Optional[float] = None          # absolute 0..100 override
    vessel_availability: Optional[float] = None        # 0..1 override

    def active(self) -> bool:
        return any(
            v is not None
            for v in (self.freight_change_pct, self.congestion_score, self.vessel_availability)
        )

    def to_dict(self) -> dict:
        return {
            "freight_change_pct": self.freight_change_pct,
            "congestion_score": self.congestion_score,
            "vessel_availability": self.vessel_availability,
        }


@dataclass
class DecisionRequest:
    commodity: str
    cargo_tonnes: Decimal
    origin: str
    destination: str
    laycan_start: date
    laycan_end: date
    required_arrival: Optional[date] = None
    currency: str = DEFAULT_CURRENCY
    scenario: ScenarioOverrides = field(default_factory=ScenarioOverrides)

    def __post_init__(self):
        self.cargo_tonnes = Decimal(str(self.cargo_tonnes))


@dataclass
class Explainability:
    reasons: list[str]
    positive_factors: list[str]
    negative_factors: list[str]
    model_version: dict          # per-engine/model versions used
    data_freshness: list[dict]   # freshness entries for the datasets consumed

    def to_dict(self) -> dict:
        return {
            "reasons": self.reasons,
            "positive_factors": self.positive_factors,
            "negative_factors": self.negative_factors,
            "model_version": self.model_version,
            "data_freshness": self.data_freshness,
        }


@dataclass
class DecisionResult:
    request: dict
    scenario: dict
    market: dict                       # market pressure result
    freight_forecast: dict             # band + model provenance
    recommended_vessel: Optional[dict] # top candidate (or None)
    compatibility: Optional[dict]
    congestion: Optional[dict]
    eta: Optional[dict]
    demurrage: Optional[dict]
    total_landed_cost: Optional[dict]
    recommended_contract: dict         # spot-vs-contract result
    risk: dict                         # unified risk result
    timing_decision: str               # FIX_NOW | WAIT | PARTIAL_FIX | MONITOR
    timing: dict                       # full fix/wait result
    expected_savings: Optional[dict]   # {amount, currency}
    confidence: Optional[float]
    ranked_vessels: list[dict]
    excluded_vessels: list[dict]
    explainability: dict
    notes: list[str]
    # What the headline cost covers and what was not supplied (D11).
    total_landed_cost_basis: Optional[dict] = None
    # Which inputs came from stored data vs documented defaults (D12).
    data_quality: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "request": self.request,
            "scenario": self.scenario,
            "market": self.market,
            "freight_forecast": self.freight_forecast,
            "recommended_vessel": self.recommended_vessel,
            "compatibility": self.compatibility,
            "congestion": self.congestion,
            "eta": self.eta,
            "demurrage": self.demurrage,
            "total_landed_cost": self.total_landed_cost,
            "recommended_contract": self.recommended_contract,
            "risk": self.risk,
            "timing_decision": self.timing_decision,
            "timing": self.timing,
            "expected_savings": self.expected_savings,
            "confidence": self.confidence,
            "ranked_vessels": self.ranked_vessels,
            "excluded_vessels": self.excluded_vessels,
            "explainability": self.explainability,
            "notes": self.notes,
            "total_landed_cost_basis": self.total_landed_cost_basis,
            "data_quality": self.data_quality,
        }


def _f(v) -> Optional[float]:
    return float(v) if v is not None else None


def _is_zero(money: Optional[dict]) -> bool:
    """True if a Money dict is absent or its amount is zero."""
    if not money or money.get("amount") in (None, ""):
        return True
    try:
        return Decimal(str(money["amount"])) == 0
    except Exception:
        return False


def _apply_freight_change(rate: Optional[Decimal], pct: Optional[float]) -> Optional[Decimal]:
    if rate is None:
        return None
    if pct is None:
        return rate
    return (rate * (Decimal("1") + Decimal(str(pct)) / Decimal("100"))).quantize(Decimal("0.01"))


def _require_known_lane(origin: str, destination: str) -> None:
    """Reject a lane whose origin/destination is not in the catalog.

    Previously an unknown lane ("Narnia" -> "Atlantis") returned a successful
    decision built entirely on the planning default, which looks authoritative
    but is not grounded in any data.
    """
    if not Port.objects.filter(name__iexact=destination.strip()).exists():
        known = ", ".join(
            Port.objects.filter(coast=Port.Coast.EAST_COAST_INDIA)
            .order_by("name")
            .values_list("name", flat=True)
        )
        raise DecisionError(
            f"Unknown destination port '{destination.strip()}'. "
            f"Known East Coast destinations: {known or 'none loaded'}."
        )
    if not Origin.objects.filter(name__iexact=origin.strip()).exists():
        known = ", ".join(Origin.objects.order_by("name").values_list("name", flat=True))
        raise DecisionError(
            f"Unknown origin '{origin.strip()}'. Known origins: {known or 'none loaded'}."
        )


def _positive_rate(rate: Optional[Decimal]) -> Decimal:
    """Working rate for downstream engines.

    Only a MISSING rate falls back to the documented planning default. A rate
    that is present but not positive is an invalid request (e.g. a scenario that
    wipes out freight), not "missing data" - it must never be silently replaced.
    """
    if rate is None:
        return DEFAULT_SPOT_RATE
    if rate <= 0:
        raise DecisionError("Freight rate must stay positive after applying the scenario.")
    return rate


def _latest_generation(route, vessel_type: str) -> list:
    """Rows of the most recent forecast generation for the lane, nearest target
    first. Prefers the recommended vessel's type, then falls back to any type so a
    stored lane forecast still drives the decision."""
    if route is None:
        return []
    attempts = [vessel_type] if vessel_type else []
    attempts.append(None)
    for vt in attempts:
        qs = FreightForecast.objects.filter(route=route)
        if vt:
            qs = qs.filter(vessel_type=vt)
        latest = qs.aggregate(m=Max("generated_at"))["m"]
        if latest is not None:
            return list(qs.filter(generated_at=latest).order_by("target_date"))
    return []


def _horizon_rows(rows: list) -> dict:
    """Map forecast rows onto the 7d/14d/30d horizons the timing engine uses."""
    out: dict = {}
    for row in rows:
        days = (row.target_date - row.generated_at.date()).days
        for label, (lo, hi) in HORIZON_WINDOWS.items():
            if lo <= days <= hi and label not in out:
                out[label] = row
    return out


def _current_rate(route, vessel_type: str):
    """Latest observed USD rate for the lane (<= OBSERVATION_MAX_AGE_DAYS old).

    Returns (rate, source_label, raw_source) or (None, None, None); raw_source is
    the stored provenance string so callers can recognise synthetic demo rows."""
    if route is None:
        return None, None, None
    cutoff = timezone.now().date() - timedelta(days=OBSERVATION_MAX_AGE_DAYS)
    base = FreightObservation.objects.filter(
        route=route, currency="USD", observed_on__gte=cutoff
    )
    for qs in ([base.filter(vessel_type=vessel_type)] if vessel_type else []) + [base]:
        obs = qs.order_by("-observed_on").first()
        if obs is not None:
            return obs.rate_per_tonne, f"FreightObservation:{obs.rate_type}", obs.source
    return None, None, None


SYNTHETIC_PREFIXES = ("synthetic", "demo")


def _is_synthetic(label: Optional[str]) -> bool:
    """True for provenance/model labels written by the demo-data generator."""
    return bool(label) and str(label).strip().lower().startswith(SYNTHETIC_PREFIXES)


def _band_volatility(low, mid, high) -> Optional[float]:
    """Freight uncertainty (0..1) from the forecast band, or None if unknown."""
    if mid is None or low is None or high is None or mid <= 0 or high <= low:
        return None
    half_width = (high - low) / (Decimal("2") * mid)
    return float(min(Decimal("1"), half_width / REF_BAND_HALF_WIDTH))


def _cost_basis(components: Optional[dict]) -> Optional[dict]:
    """Which voyage-cost components carry a value and which were not supplied."""
    if not components:
        return None
    included, missing = [], []
    for name, money in components.items():
        (missing if _is_zero(money) else included).append(name)
    return {
        "scope": (
            "Voyage cost: freight, bunkers, port, canal, demurrage and other voyage "
            "charges. Excludes commodity price, duties and insurance."
        ),
        "included": included,
        "not_provided": missing,
        "complete": not missing,
    }


def _freight_model_version() -> dict:
    """Model name/version + generation time from the latest stored forecast."""
    latest = FreightForecast.objects.order_by("-generated_at").first()
    if latest is None:
        return {"freight_model": None, "freight_model_version": None, "generated_at": None}
    return {
        "freight_model": latest.model_name or None,
        "freight_model_version": latest.model_version or None,
        "generated_at": latest.generated_at.isoformat() if latest.generated_at else None,
    }


# Input-validation errors raised by the composed engines. They describe a bad
# request, so they are surfaced as DecisionError (HTTP 400), never as a 500.
_ENGINE_INPUT_ERRORS = (
    FixWaitError,
    SpotVsContractError,
    RecommendationError,
    MarketPressureError,
    ArithmeticError,  # decimal.InvalidOperation / OverflowError on extreme values
)


def evaluate_decision(req: DecisionRequest) -> DecisionResult:
    """Compose the engines into a single, explainable decision."""
    try:
        return _evaluate_decision(req)
    except DecisionError:
        raise
    except _ENGINE_INPUT_ERRORS as exc:
        raise DecisionError(str(exc) or "Invalid decision request.") from exc


def _evaluate_decision(req: DecisionRequest) -> DecisionResult:
    if req.cargo_tonnes is None or req.cargo_tonnes <= 0:
        raise DecisionError("cargo_tonnes must be positive.")
    if req.laycan_end < req.laycan_start:
        raise DecisionError("laycan_end cannot be before laycan_start.")

    _require_known_lane(req.origin, req.destination)

    scenario = req.scenario
    notes: list[str] = []
    positives: list[str] = []
    negatives: list[str] = []
    reasons: list[str] = []

    # --- 1. Vessel recommendation (reuses compatibility/congestion/ETA/voyage/
    #        suitability per candidate). Restrict to open vessels by default. ---
    open_vessels = Vessel.objects.filter(
        availability_status=Vessel.AvailabilityStatus.OPEN
    )
    rec: RecommendationResult = recommend_vessels(
        RecommendationRequest(
            origin=req.origin,
            destination=req.destination,
            cargo_tonnes=req.cargo_tonnes,
            commodity=req.commodity,
            laycan_start=req.laycan_start,
            laycan_end=req.laycan_end,
            currency=req.currency,
        ),
        vessels=open_vessels,
    )
    notes.extend(rec.notes)
    top = rec.ranked_vessels[0] if rec.ranked_vessels else None

    # --- 2. Freight: current rate, forecast horizons, band, volatility ---
    route = _resolve_route(req.origin, req.destination)
    vessel_type = top.vessel_type if top else ""
    rows = _latest_generation(route, vessel_type)
    horizons = _horizon_rows(rows)
    first = rows[0] if rows else None
    mid = first.predicted_rate_per_tonne if first else None
    low = (first.lower_bound if first.lower_bound is not None else mid) if first else None
    high = (first.upper_bound if first.upper_bound is not None else mid) if first else None

    # "Current" market rate: a recent REAL observation, else the nearest forecast.
    current, current_source, current_raw_source = _current_rate(route, vessel_type)
    if current is None and mid is not None:
        current, current_source = mid, "forecast_nearest"
    # Demo rows are labelled at the source; never let them pass as market data.
    uses_synthetic = _is_synthetic(current_raw_source) or (
        first is not None and _is_synthetic(first.model_name)
    )
    uses_default_rate = current is None
    base_rate = DEFAULT_SPOT_RATE if uses_default_rate else current
    if uses_default_rate:
        notes.append(
            "No stored freight observation or forecast for this lane; using a "
            "documented planning spot rate (labelled). Results are not lane-specific."
        )
    # Scenario: shift the working rate used for costing.
    working_rate = _apply_freight_change(base_rate, scenario.freight_change_pct)
    effective_rate = _positive_rate(working_rate)

    # Forecasts for the timing engine, with their stored confidence. A freight
    # scenario means "rates move by X% from today", so it overrides the stored
    # forecasts relative to the UNSHIFTED current rate.
    forecasts: dict = {}
    confidences: dict = {}
    if scenario.freight_change_pct is not None and not uses_default_rate:
        shifted = _apply_freight_change(base_rate, scenario.freight_change_pct)
        # Override only the horizons that really have a stored forecast (so no
        # horizon - and no neutral confidence - is invented); with none stored,
        # express the scenario at the 7-day horizon.
        for label in (sorted(horizons) or ["7d"]):
            forecasts[label] = shifted
            row = horizons.get(label)
            confidences[label] = float(row.confidence) if row is not None and row.confidence is not None else None
    else:
        for label, row in horizons.items():
            forecasts[label] = row.predicted_rate_per_tonne
            confidences[label] = float(row.confidence) if row.confidence is not None else None

    freight_volatility = _band_volatility(low, mid, high)

    freight_forecast = {
        "lane": {"origin": req.origin, "destination": req.destination, "vessel_type": vessel_type or None},
        "band": {
            "low": str(low) if low is not None else None,
            "mid": str(mid) if mid is not None else None,
            "high": str(high) if high is not None else None,
        },
        "working_rate": str(working_rate) if working_rate is not None else None,
        "current_rate": str(current) if current is not None else None,
        "current_rate_source": current_source or "planning_default",
        "horizons": {k: str(v) for k, v in forecasts.items()},
        "source": "FreightForecast" if mid is not None else "planning_default",
        **_freight_model_version(),
    }

    # --- 3. Market pressure (scenario congestion feeds it) ---
    congestion_score = scenario.congestion_score
    if congestion_score is None and top is not None:
        congestion_score = (top.risk or {}).get("congestion_score")
    weather_risk = (top.risk or {}).get("weather_risk") if top else None

    market = compute_market_pressure(
        MarketPressureInput(
            vessel_supply=scenario.vessel_availability,
            freight_volatility=freight_volatility,
            port_congestion=_f(congestion_score),
        )
    ).to_dict()

    # --- 4. Unified risk (composes the real per-vessel risk signals) ---
    demurrage = top.demurrage if top else None
    eta = top.eta if top else None
    risk = score_risk(
        RiskInput(
            freight_volatility=freight_volatility,
            port_congestion=_f(congestion_score),
            weather_risk=weather_risk,
            eta_delay_probability=(eta or {}).get("delay_probability") if eta else None,
            expected_demurrage_cost=(
                float(demurrage["amount"]) if demurrage and demurrage.get("amount") else None
            ),
        )
    ).to_dict()

    # --- 5. Fix / Wait timing (before contract: its expected move feeds it) ---
    days_to_deadline = None
    ref = req.required_arrival or req.laycan_end
    if ref is not None:
        days_to_deadline = max(0, (ref - timezone.now().date()).days)
    timing_current = base_rate  # unshifted "today" rate
    timing = decide_fix_wait(
        FixWaitInput(
            current_rate=timing_current,
            forecast_7d=forecasts.get("7d"),
            forecast_14d=forecasts.get("14d"),
            forecast_30d=forecasts.get("30d"),
            confidence_7d=confidences.get("7d"),
            confidence_14d=confidences.get("14d"),
            confidence_30d=confidences.get("30d"),
            days_to_deadline=days_to_deadline,
            vessel_availability=scenario.vessel_availability,
            congestion_score=_f(congestion_score),
            freight_volatility=freight_volatility,
        )
    ).to_dict()
    # Confidence is the forecast's own; it is unknown unless a stored forecast
    # row actually carried one (the engine's neutral 0.5 is not a measurement).
    confidence = (
        timing.get("effective_confidence")
        if any(c is not None for c in confidences.values())
        else None
    )

    # --- 6. Contract strategy (spot vs short/medium/multi-voyage) ---
    strategy = compare_strategies(
        SpotVsContractInput(
            spot_freight_per_tonne=effective_rate,
            cargo_tonnes=req.cargo_tonnes,
            freight_volatility=freight_volatility,
            base_demurrage_cost=(
                Decimal(str(demurrage["amount"])) if demurrage and demurrage.get("amount") else None
            ),
            congestion_score=_f(congestion_score),
            currency=req.currency,
            expected_market_move_pct=timing.get("expected_move_pct"),
        )
    ).to_dict()

    # --- 7. Voyage cost (from the top candidate's voyage economics) ---
    total_landed_cost = top.estimated_total_cost if top else None
    components = (top.voyage_economics or {}).get("cost_components") if top else None
    # If the recommendation's per-type economics had no freight rate (its exact
    # vessel class lacked a forecast) but we resolved a lane working rate, compute
    # the voyage cost from that rate so the headline total is grounded, not 0.
    if (
        top is not None
        and working_rate is not None
        and route is not None
        and route.distance_nm is not None
        and _is_zero(total_landed_cost)
    ):
        vessel_obj = Vessel.objects.filter(pk=top.vessel_id).only("speed").first()
        speed = vessel_obj.speed if vessel_obj and vessel_obj.speed else None
        if speed is not None:
            try:
                ve = compute_voyage_economics(
                    VoyageEconomicsInput(
                        distance_nm=route.distance_nm,
                        speed_kn=speed,
                        cargo_tonnes=req.cargo_tonnes,
                        freight_rate_per_tonne=working_rate,
                        currency=req.currency,
                    )
                )
                total_landed_cost = ve.total_voyage_cost.to_dict()
                components = {k: v.to_dict() for k, v in ve.cost_components.items()}
            except VoyageEconomicsError:
                pass
    cost_basis = _cost_basis(components)
    if cost_basis and not cost_basis["complete"]:
        notes.append(
            "Total cost covers only: " + ", ".join(cost_basis["included"] or ["nothing"])
            + ". Not provided (zero): " + ", ".join(cost_basis["not_provided"]) + "."
        )

    # --- explainability ---
    if top is not None:
        positives.append(
            f"Top vessel {top.vessel_name} scores {top.suitability_score:.0f}/100 on suitability."
        )
        reasons.append(
            f"Recommended {top.vessel_name} ({top.vessel_type}) for "
            f"{req.origin} → {req.destination}."
        )
    else:
        negatives.append("No compatible open vessel was found for this requirement.")
    if rec.excluded_vessels:
        negatives.append(
            f"{len(rec.excluded_vessels)} vessel(s) excluded as incompatible with the port."
        )
    reasons.append(
        f"Contract: {strategy['recommended_strategy']} (lowest risk-adjusted cost)."
    )
    reasons.append(f"Timing: {timing['decision']} — {timing['reason']}")
    (positives if risk["overall_score"] < 50 else negatives).append(
        f"Overall risk {risk['overall_score']:.0f}/100 ({risk['risk_level']})."
    )
    if congestion_score is not None:
        (negatives if congestion_score >= 55 else positives).append(
            f"Destination congestion {float(congestion_score):.0f}/100."
        )
    if market["classification"] in ("TIGHT", "EXTREMELY_TIGHT"):
        negatives.append(f"Market is {market['classification']} (index {market['index']:.0f}).")
    else:
        positives.append(f"Market is {market['classification']} (index {market['index']:.0f}).")
    if scenario.active():
        reasons.append(f"Scenario applied: {scenario.to_dict()}.")
    if uses_default_rate:
        negatives.append(
            "Freight is a planning default (no stored observation or forecast): the "
            "result is not specific to this lane."
        )
    if uses_synthetic:
        negatives.append(
            "Freight inputs are SYNTHETIC demo data, not market data: do not treat "
            "this recommendation as a market view."
        )
    if freight_volatility is None:
        negatives.append("Freight volatility is unknown (no forecast band) and was excluded.")

    data_quality = {
        "freight_source": "FreightForecast" if mid is not None else "planning_default",
        "current_rate_source": current_source or "planning_default",
        "forecast_horizons": sorted(forecasts),
        "forecast_confidence_known": any(c is not None for c in confidences.values()),
        "freight_volatility_source": "forecast_band" if freight_volatility is not None else None,
        "uses_planning_defaults": uses_default_rate,
        "uses_synthetic_data": uses_synthetic,
        "lane_specific": route is not None and not uses_default_rate,
        "unknown_risk_factors": risk.get("unknown_factors", []),
    }

    explain = Explainability(
        reasons=reasons,
        positive_factors=positives,
        negative_factors=negatives,
        model_version={
            **_freight_model_version(),
            "suitability_engine": "vessel_suitability@rule-based",
            "risk_engine": "risk_engine@rule-based",
            "timing_engine": "fix_wait@rule-based",
        },
        data_freshness=_data_freshness(),
    )

    return DecisionResult(
        request={
            "commodity": req.commodity,
            "cargo_tonnes": str(req.cargo_tonnes),
            "origin": req.origin,
            "destination": req.destination,
            "laycan_start": req.laycan_start.isoformat(),
            "laycan_end": req.laycan_end.isoformat(),
            "required_arrival": req.required_arrival.isoformat() if req.required_arrival else None,
            "currency": req.currency,
        },
        scenario=scenario.to_dict(),
        market=market,
        freight_forecast=freight_forecast,
        recommended_vessel=top.to_dict() if top else None,
        compatibility=top.compatibility if top else None,
        congestion={"score": _f(congestion_score)} if congestion_score is not None else None,
        eta=eta,
        demurrage=demurrage,
        total_landed_cost=total_landed_cost,
        recommended_contract=strategy,
        risk=risk,
        timing_decision=timing["decision"],
        timing=timing,
        expected_savings={
            "amount": strategy["expected_savings"],
            "currency": strategy["currency"],
        },
        confidence=confidence,
        ranked_vessels=[v.to_dict() for v in rec.ranked_vessels],
        excluded_vessels=[e.to_dict() for e in rec.excluded_vessels],
        explainability=explain.to_dict(),
        notes=notes,
        total_landed_cost_basis=cost_basis,
        data_quality=data_quality,
    )


def _data_freshness() -> list[dict]:
    """Freshness of the datasets this decision consumed (best-effort)."""
    try:
        from apps.ingestion.freshness import data_freshness

        relevant = {"ais_positions", "weather", "marine", "trade", "port_congestion"}
        return [e.to_dict() for e in data_freshness() if e.dataset in relevant]
    except Exception:  # freshness is observability only — never block a decision
        return []
