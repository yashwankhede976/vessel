"""The scheduler runs sources + the alert sweep and isolates failures (D27)."""
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.ingestion.management.commands import run_scheduler as sched

RUN = "apps.ingestion.management.commands.run_scheduler.run_source"
SWEEP = "apps.ingestion.management.commands.run_scheduler.sweep_alerts"


class RunCycleTests(TestCase):
    def test_runs_every_source_then_the_alert_sweep(self):
        order = []
        with mock.patch(RUN, side_effect=lambda k: order.append(k) or SimpleNamespace(status="success")), \
             mock.patch(SWEEP, side_effect=lambda **kw: order.append("sweep") or {"checked": 1, "raised": 0, "errors": 0}):
            summary = sched.run_cycle(["open_meteo", "world_bank"])
        self.assertEqual(order, ["open_meteo", "world_bank", "sweep"])
        self.assertEqual(summary["sources"], {"open_meteo": "success", "world_bank": "success"})

    def test_a_crashing_source_does_not_stop_the_others_or_the_sweep(self):
        def run(key):
            if key == "open_meteo":
                raise RuntimeError("provider down")
            return SimpleNamespace(status="success")

        with mock.patch(RUN, side_effect=run), \
             mock.patch(SWEEP, return_value={"checked": 0, "raised": 0, "errors": 0}) as sweep:
            summary = sched.run_cycle(["open_meteo", "world_bank"])
        self.assertEqual(summary["sources"], {"open_meteo": "crashed", "world_bank": "success"})
        sweep.assert_called_once()

    def test_a_crashing_sweep_is_reported_not_raised(self):
        with mock.patch(RUN, return_value=SimpleNamespace(status="success")), \
             mock.patch(SWEEP, side_effect=RuntimeError("boom")):
            summary = sched.run_cycle(["world_bank"])
        self.assertEqual(summary["alerts"]["errors"], 1)


class SchedulerCommandTests(TestCase):
    def test_once_runs_a_single_pass_and_returns(self):
        out = StringIO()
        with mock.patch(RUN, return_value=SimpleNamespace(status="success")) as run, \
             mock.patch(SWEEP, return_value={"checked": 0, "raised": 0, "errors": 0}), \
             mock.patch.object(sched.time, "sleep") as sleep:
            call_command("run_scheduler", "--once", "--sources", "world_bank", stdout=out)
        run.assert_called_once_with("world_bank")
        sleep.assert_not_called()
        self.assertIn("cycle done", out.getvalue())

    def test_rejects_sources_that_need_configuration(self):
        for bad in ("imd", "aisstream", "nonsense"):
            with self.subTest(source=bad):
                with self.assertRaises(CommandError):
                    call_command("run_scheduler", "--once", "--sources", bad)

    def test_rejects_an_interval_that_would_hammer_providers(self):
        with self.assertRaises(CommandError):
            call_command("run_scheduler", "--interval", "5")

    def test_loops_with_the_requested_interval(self):
        # Stop the endless loop after the second sleep.
        with mock.patch(RUN, return_value=SimpleNamespace(status="success")), \
             mock.patch(SWEEP, return_value={"checked": 0, "raised": 0, "errors": 0}), \
             mock.patch.object(sched.time, "sleep", side_effect=[None, KeyboardInterrupt]) as sleep:
            with self.assertRaises(KeyboardInterrupt):
                call_command("run_scheduler", "--interval", "120", "--sources", "world_bank")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 120])
