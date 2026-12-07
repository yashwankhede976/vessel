"""Security configuration: headers, middleware and secret-key handling."""
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APITestCase

BACKEND_DIR = Path(__file__).resolve().parents[3]


def _import_settings(env_overrides: dict) -> subprocess.CompletedProcess:
    """Import config.settings in a clean subprocess with a controlled env."""
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(BACKEND_DIR)}
    env.update(env_overrides)
    code = "import config.settings as s; print(len(s.SECRET_KEY), s.SECRET_KEY == s.DEV_INSECURE_SECRET_KEY)"
    return subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=BACKEND_DIR,
        capture_output=True, text=True, timeout=60,
    )


class SecurityHeaderTests(APITestCase):
    def test_responses_carry_clickjacking_and_nosniff_headers(self):
        resp = self.client.get(reverse("v1:health"))
        self.assertEqual(resp["X-Frame-Options"], "DENY")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp["Referrer-Policy"], "same-origin")

    def test_security_middleware_is_enabled(self):
        for mw in (
            "django.middleware.clickjacking.XFrameOptionsMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
        ):
            self.assertIn(mw, settings.MIDDLEWARE)

    def test_json_api_posts_still_work_without_a_csrf_token(self):
        """DRF views are CSRF-exempt; adding the middleware must not break them."""
        resp = self.client.post(reverse("v1:risk:score"), {"freight_volatility": 0.5}, format="json")
        self.assertEqual(resp.status_code, 200)


class SecretKeyHandlingTests(SimpleTestCase):
    def test_empty_secret_counts_as_unset_in_development(self):
        """compose passes DJANGO_SECRET_KEY='' when unset; it must not become ''."""
        out = _import_settings({"DJANGO_ENV": "development", "DJANGO_SECRET_KEY": "", "SECRET_KEY": ""})
        self.assertEqual(out.returncode, 0, out.stderr[-400:])
        length, is_dev_default = out.stdout.split()
        self.assertGreater(int(length), 0)
        self.assertEqual(is_dev_default, "True")

    def test_explicit_secret_wins_over_the_dev_default(self):
        out = _import_settings({"DJANGO_ENV": "development", "SECRET_KEY": "k" * 60})
        self.assertEqual(out.stdout.split(), ["60", "False"])

    def test_production_refuses_to_start_without_a_real_secret(self):
        base = {
            "DJANGO_ENV": "production", "DEBUG": "false",
            "DATABASE_URL": "postgres://u:p@db.example/vessel",
            "DJANGO_ALLOWED_HOSTS": "api.example.com",
        }
        for secret in ("", "dev-insecure-change-me", "short"):
            with self.subTest(secret=secret):
                out = _import_settings({**base, "SECRET_KEY": secret})
                self.assertNotEqual(out.returncode, 0)
                self.assertIn("ImproperlyConfigured", out.stderr)
                self.assertIn("SECRET_KEY", out.stderr)

    def test_production_starts_with_a_valid_configuration(self):
        out = _import_settings({
            "DJANGO_ENV": "production", "DEBUG": "false", "SECRET_KEY": "s" * 64,
            "DATABASE_URL": "postgres://u:p@db.example/vessel",
            "DJANGO_ALLOWED_HOSTS": "api.example.com",
        })
        self.assertEqual(out.returncode, 0, out.stderr[-400:])
