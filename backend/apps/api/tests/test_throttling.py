"""Throttling: the limit must key on the socket address, not on a header the
client controls (X-Forwarded-For), and compute endpoints must be limited."""
from unittest import mock

from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.throttling import ScopedRateThrottle


class ThrottleIdentityTests(APITestCase):
    def setUp(self):
        cache.clear()

    def _chat(self, **extra):
        return self.client.post(
            reverse("v1:chat:chat"), {"message": "hello"}, format="json", **extra
        )

    def test_rotating_x_forwarded_for_does_not_bypass_the_limit(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"chat": "3/min"}):
            for _ in range(3):
                self.assertEqual(self._chat().status_code, status.HTTP_200_OK)
            # Limit reached. A fresh spoofed address on every call must NOT help.
            for i in range(5):
                resp = self._chat(HTTP_X_FORWARDED_FOR=f"10.9.{i}.{i}")
                self.assertEqual(resp.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_trusted_proxy_count_defaults_to_zero(self):
        from rest_framework.settings import api_settings

        self.assertEqual(api_settings.NUM_PROXIES, 0)


class ComputeThrottleTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_compute_endpoint_is_rate_limited(self):
        url = reverse("v1:risk:score")
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"compute": "2/min"}):
            codes = [self.client.post(url, {"freight_volatility": 0.5}, format="json").status_code
                     for _ in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])

    def test_429_uses_the_json_error_envelope(self):
        url = reverse("v1:risk:score")
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"compute": "1/min"}):
            self.client.post(url, {}, format="json")
            resp = self.client.post(url, {}, format="json")
        self.assertEqual(resp.status_code, 429)
        self.assertIn("application/json", resp["Content-Type"])
        self.assertFalse(resp.json()["success"])
