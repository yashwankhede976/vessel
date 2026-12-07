"""Weather domain API routes (v1).

Not implemented yet: every path answers 501 in the standard error envelope
rather than an empty 200. Replace the catch-all with real routes when the
weather endpoints land. See docs/API_CONVENTIONS.md.
"""
from django.urls import re_path

from apps.api.views import not_implemented

app_name = "weather"

urlpatterns = [
    re_path(r"^.*$", not_implemented("weather"), name="not_implemented"),
]
