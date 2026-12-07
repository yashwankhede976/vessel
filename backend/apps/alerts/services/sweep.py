"""Alert sweep: feed the detectors with real, stored signals.

The detectors in generation.py are pure checks that take already-computed
inputs; nothing used to call them outside tests, so no alert was ever raised.
This sweep gathers the signals from stored data and runs the detectors. Each
signal that cannot be computed is skipped (never invented), and one failing
check never stops the others.

Signals:
  * port congestion  -> congestion engine score for every East Coast port
  * marine warnings  -> latest MarineObservation severity per port
  * freight move     -> latest REAL observation vs the one ~7 days earlier
                        (an observed change, not a forecast)
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Optional


from apps.alerts.services import generation as gen
from apps.catalog.models import FreightObservation, Port, Route
from apps.operations.models import MarineObservation
from apps.operations.services.congestion_service import score_port_congestion

logger = logging.getLogger("vessel.alerts")

#: The reference observation for a freight move is the newest one at least this
#: many days older than the latest, but no more than MAX_LOOKBACK_DAYS older.
MOVE_WINDOW_DAYS = 7
MAX_LOOKBACK_DAYS = 21


def _observed_move(route: Route):
    """(latest_rate, reference_rate) from stored USD observations, or None."""
    qs = FreightObservation.objects.filter(route=route, currency="USD").order_by("-observed_on")
    latest = qs.first()
    if latest is None:
        return None
    oldest_ok = latest.observed_on - timedelta(days=MAX_LOOKBACK_DAYS)
    newest_ok = latest.observed_on - timedelta(days=MOVE_WINDOW_DAYS)
    ref = qs.filter(observed_on__lte=newest_ok, observed_on__gte=oldest_ok).first()
    if ref is None:
        return None
    return latest.rate_per_tonne, ref.rate_per_tonne


def _safe(label: str, fn, stats: dict) -> Optional[object]:
    """Run one check; log and count a failure instead of aborting the sweep."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 - a bad signal must not stop the sweep
        logger.exception("alert sweep check failed: %s", label)
        stats["errors"] += 1
        return None


def sweep_alerts(*, notify: bool = True) -> dict:
    """Evaluate every detector against current stored data.

    Returns counts: {"checked": int, "raised": int, "errors": int}. Re-running is
    safe: alerts are de-duplicated on a stable fingerprint.
    """
    stats = {"checked": 0, "raised": 0, "errors": 0}

    def record(alert) -> None:
        stats["checked"] += 1
        if alert is not None:
            stats["raised"] += 1

    for port in Port.objects.filter(coast=Port.Coast.EAST_COAST_INDIA):
        score = _safe(
            f"congestion {port.name}",
            lambda p=port: score_port_congestion(p).congestion_score,
            stats,
        )
        if score is not None:
            record(_safe(
                f"congestion alert {port.name}",
                lambda p=port, s=score: gen.detect_congestion(
                    entity=p.name, congestion_score=s, port=p, notify=notify),
                stats,
            ))
        obs = MarineObservation.objects.filter(port=port).order_by("-timestamp").first()
        if obs is not None and obs.severity:
            record(_safe(
                f"marine alert {port.name}",
                lambda p=port, o=obs: gen.detect_marine_warning(
                    entity=p.name, severity_level=str(o.severity), port=p, notify=notify),
                stats,
            ))

    for route in Route.objects.select_related("origin", "destination_port"):
        move = _observed_move(route)
        if move is None:
            continue
        latest, reference = move
        record(_safe(
            f"freight move {route}",
            lambda r=route, c=latest, ref=reference: gen.detect_freight_move(
                entity=f"{r.origin.name} → {r.destination_port.name}",
                current_rate=c, reference_rate=ref, route=r, notify=notify),
            stats,
        ))

    logger.info("alert sweep done: %s", stats)
    return stats
