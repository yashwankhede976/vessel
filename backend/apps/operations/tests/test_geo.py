"""PostGIS toggle: portable lat/lon is always kept; geom only when enabled (D33)."""
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.operations import geo


class GeoToggleTests(SimpleTestCase):
    @override_settings(USE_POSTGIS=False)
    def test_disabled_returns_no_geometry_field(self):
        self.assertFalse(geo.postgis_enabled())
        self.assertIsNone(geo.geo_point_field())

    @override_settings(USE_POSTGIS=True)
    def test_requested_but_gis_stack_missing_degrades_to_disabled(self):
        import builtins

        real_import = builtins.__import__

        def fake_import(name, *a, **k):
            if name.startswith("django.contrib.gis"):
                raise ImportError("no GDAL")
            return real_import(name, *a, **k)

        with mock.patch("builtins.__import__", side_effect=fake_import):
            self.assertFalse(geo.postgis_enabled())
            self.assertIsNone(geo.geo_point_field())
