"""Raw-response retention is opt-in, writes under RAW_DATA_DIR/<source>, and
never breaks ingestion (D33)."""
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from apps.ingestion.raw_store import raw_retention_enabled, save_raw


class RawStoreTests(SimpleTestCase):
    def test_disabled_by_default_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            INGESTION_SAVE_RAW=False, RAW_DATA_DIR=Path(tmp)
        ):
            self.assertFalse(raw_retention_enabled())
            self.assertIsNone(save_raw("open_meteo", {"a": 1}))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_enabled_writes_json_under_the_source_directory(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            INGESTION_SAVE_RAW=True, RAW_DATA_DIR=Path(tmp)
        ):
            path = save_raw("open_meteo", {"temp": 29.5, "when": object()}, suffix="paradip")
            self.assertIsNotNone(path)
            self.assertEqual(path.parent, Path(tmp) / "open_meteo")
            self.assertTrue(path.name.endswith("_paradip.json"))
            data = json.loads(path.read_text())
            self.assertEqual(data["temp"], 29.5)
            self.assertIsInstance(data["when"], str)  # non-JSON values are stringified

    def test_filenames_are_unique_per_call(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            INGESTION_SAVE_RAW=True, RAW_DATA_DIR=Path(tmp)
        ):
            first, second = save_raw("src", {"n": 1}), save_raw("src", {"n": 2})
            self.assertNotEqual(first, second)

    def test_a_write_failure_returns_none_instead_of_raising(self):
        with tempfile.NamedTemporaryFile() as blocker, override_settings(
            INGESTION_SAVE_RAW=True, RAW_DATA_DIR=Path(blocker.name)  # a FILE, not a dir
        ):
            self.assertIsNone(save_raw("src", {"a": 1}))
