"""Run ingestion sources and the alert sweep on a fixed interval.

The framework had entry points (`run_ingestion`, `evaluate_alerts`) but nothing
that called them, so data never refreshed and no alert was ever raised.

    python manage.py run_scheduler                    # forever, hourly
    python manage.py run_scheduler --once             # one pass (cron / tests)
    python manage.py run_scheduler --interval 900 --sources open_meteo,world_bank

Each job is isolated: a failing or unavailable source is logged and the loop
continues, so one bad provider never blocks the others or the alert sweep.
"""
from __future__ import annotations

import logging
import time

from django.core.management.base import BaseCommand, CommandError

from apps.alerts.services.sweep import sweep_alerts
from apps.ingestion import sources as _sources
from apps.ingestion.tasks import run_source

logger = logging.getLogger("vessel.scheduler")

DEFAULT_SOURCES = "open_meteo,world_bank"
DEFAULT_INTERVAL_SECONDS = 3600
MIN_INTERVAL_SECONDS = 60  # guard against hammering providers
# Streaming sources run as long-lived consumers (no run()), like run_ingestion
# refuses them; they cannot be polled on an interval.
STREAMING_SOURCES = {"aisstream"}


def run_cycle(source_keys: list[str], *, notify: bool = True) -> dict:
    """One pass: every source, then the alert sweep. Never raises for a job failure."""
    summary: dict = {"sources": {}, "alerts": None}
    for key in source_keys:
        try:
            result = run_source(key)
            summary["sources"][key] = result.status
            logger.info("scheduler: source %s -> %s", key, result.status)
        except Exception:  # noqa: BLE001 - isolate each provider
            logger.exception("scheduler: source %s crashed", key)
            summary["sources"][key] = "crashed"
    try:
        summary["alerts"] = sweep_alerts(notify=notify)
    except Exception:  # noqa: BLE001
        logger.exception("scheduler: alert sweep crashed")
        summary["alerts"] = {"checked": 0, "raised": 0, "errors": 1}
    return summary


class Command(BaseCommand):
    help = "Run ingestion sources + the alert sweep periodically (or once with --once)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL_SECONDS,
                            help=f"Seconds between passes (min {MIN_INTERVAL_SECONDS}).")
        parser.add_argument("--sources", default=DEFAULT_SOURCES,
                            help="Comma-separated self-configuring source keys.")
        parser.add_argument("--once", action="store_true", help="Run a single pass and exit.")

    def handle(self, *args, **options) -> None:
        _sources.register_all()
        keys = [k.strip() for k in options["sources"].split(",") if k.strip()]
        allowed = set(_sources.SELF_CONFIGURING) - STREAMING_SOURCES
        unknown = [k for k in keys if k not in allowed]
        if unknown:
            raise CommandError(
                f"Cannot be scheduled here (needs configuration or is a streaming "
                f"consumer): {', '.join(unknown)}. Allowed: {', '.join(sorted(allowed))}."
            )
        interval = options["interval"]
        if interval < MIN_INTERVAL_SECONDS and not options["once"]:
            raise CommandError(f"--interval must be at least {MIN_INTERVAL_SECONDS} seconds.")

        while True:
            summary = run_cycle(keys)
            self.stdout.write(
                f"cycle done: sources={summary['sources']} alerts={summary['alerts']}"
            )
            if options["once"]:
                return
            time.sleep(interval)
