"""The OpenAPI schema must generate cleanly (it powers /docs and client typing)."""
from django.core.management import call_command
from django.test import SimpleTestCase


class OpenApiSchemaTests(SimpleTestCase):
    def test_schema_generates_without_warnings_or_errors(self):
        # --fail-on-warn makes drf-spectacular raise on ANY warning or error
        # (unresolved type hints, views without a serializer, ...).
        call_command("spectacular", "--file", "/dev/null", "--fail-on-warn")
