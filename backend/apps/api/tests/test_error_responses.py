"""Every error response, wherever it originates, uses the JSON envelope (D30/D31)."""
import json

from django.test import RequestFactory, SimpleTestCase
from rest_framework.test import APITestCase

from apps.api import errors


class JsonErrorHandlerTests(APITestCase):
    def _assert_envelope(self, resp, status, code):
        self.assertEqual(resp.status_code, status)
        self.assertIn("application/json", resp["Content-Type"])
        body = resp.json()
        self.assertFalse(body["success"])
        self.assertIsNone(body["data"])
        self.assertEqual(body["errors"][0]["code"], code)

    def test_unknown_api_path_is_a_json_404(self):
        self._assert_envelope(self.client.get("/api/v1/definitely-not-here/"), 404, "not_found")

    def test_previously_html_404_paths_are_json(self):
        for path in ("/api/v1/forecasts/", "/api/v1/system/", "/api/v1/congestion/", "/"):
            with self.subTest(path=path):
                self._assert_envelope(self.client.get(path), 404, "not_found")

    def test_404_does_not_leak_django_internals(self):
        body = self.client.get("/nope/").content.decode()
        self.assertNotIn("URLconf", body)
        self.assertNotIn("<html", body.lower())


class ScaffoldAreaTests(APITestCase):
    def test_unbuilt_areas_answer_501_not_an_empty_200(self):
        for area in ("cargo", "freight", "weather"):
            for path in (f"/api/v1/{area}/", f"/api/v1/{area}/anything/1/"):
                with self.subTest(path=path):
                    resp = self.client.get(path)
                    self.assertEqual(resp.status_code, 501)
                    body = resp.json()
                    self.assertFalse(body["success"])
                    self.assertEqual(body["errors"][0]["code"], "not_implemented")
                    self.assertIn(area, body["errors"][0]["detail"])

    def test_all_methods_are_covered(self):
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                resp = getattr(self.client, method)("/api/v1/cargo/x/", {}, format="json")
                self.assertEqual(resp.status_code, 501)


class HandlerUnitTests(SimpleTestCase):
    def test_server_error_handler_returns_the_envelope(self):
        resp = errors.server_error(RequestFactory().get("/boom"))
        self.assertEqual(resp.status_code, 500)
        body = json.loads(resp.content)
        self.assertEqual(body["errors"][0]["code"], "server_error")

    def test_bad_request_and_permission_handlers(self):
        rf = RequestFactory().get("/x")
        self.assertEqual(errors.bad_request(rf).status_code, 400)
        self.assertEqual(errors.permission_denied(rf).status_code, 403)
