"""Evaluate the alert detectors against current stored data.

    python manage.py evaluate_alerts

Safe to run repeatedly (alerts are de-duplicated). Intended for cron / the
scheduler; see also `run_scheduler`.
"""
from django.core.management.base import BaseCommand

from apps.alerts.services.sweep import sweep_alerts


class Command(BaseCommand):
    help = "Run the alert detectors (congestion, marine warnings, freight moves) on stored data."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--no-notify", action="store_true",
            help="Create alerts but do not dispatch notifications.",
        )

    def handle(self, *args, **options) -> None:
        stats = sweep_alerts(notify=not options["no_notify"])
        self.stdout.write(
            f"Alert sweep: checked={stats['checked']} raised={stats['raised']} "
            f"errors={stats['errors']}"
        )
