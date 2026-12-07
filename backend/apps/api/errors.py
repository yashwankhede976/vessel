"""JSON handlers for errors raised outside DRF views.

DRF's exception handler covers errors inside API views. Unmatched URLs and
failures in middleware/URL resolution never reach it, so Django would answer
with an HTML page. These handlers keep every response in the API's envelope:

    {"success": false, "data": null, "errors": [{"code": ..., "detail": ...}]}
"""
from __future__ import annotations

from django.http import JsonResponse


def _envelope(status: int, code: str, detail: str) -> JsonResponse:
    return JsonResponse(
        {"success": False, "data": None, "errors": [{"code": code, "detail": detail}]},
        status=status,
    )


def bad_request(request, exception=None):
    return _envelope(400, "bad_request", "The request could not be understood.")


def permission_denied(request, exception=None):
    return _envelope(403, "permission_denied", "You do not have permission to do that.")


def not_found(request, exception=None):
    return _envelope(404, "not_found", "No such endpoint.")


def server_error(request):
    return _envelope(500, "server_error", "An unexpected error occurred.")
