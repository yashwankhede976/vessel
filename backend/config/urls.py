"""Root URL configuration for the Vessel backend.

The API is versioned by namespace: everything under /api/v1/ resolves to the
`v1` namespace, which DRF's NamespaceVersioning uses to set request.version.
"""
from django.urls import include, path

urlpatterns = [
    # Versioned API. The "v1" namespace drives NamespaceVersioning.
    path("api/v1/", include(("apps.api.v1.urls", "v1"), namespace="v1")),
]

# Keep errors that never reach DRF (unmatched URLs, middleware failures) in the
# API's JSON error envelope instead of Django's HTML pages.
handler400 = "apps.api.errors.bad_request"
handler403 = "apps.api.errors.permission_denied"
handler404 = "apps.api.errors.not_found"
handler500 = "apps.api.errors.server_error"
