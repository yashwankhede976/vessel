"""Shared API views."""
from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView


def not_implemented(feature: str):
    """A view for a documented-but-unbuilt API area.

    Answers 501 in the standard error envelope instead of the misleading
    '200 {}' an empty router produced, so clients cannot mistake "no endpoint
    yet" for "no data".
    """

    class NotImplementedAPIView(APIView):
        authentication_classes: list = []
        permission_classes: list = []
        schema = None  # keep unbuilt areas out of the OpenAPI document

        def _respond(self, request, *args, **kwargs):
            return Response(
                {
                    "success": False,
                    "data": None,
                    "errors": [{
                        "code": "not_implemented",
                        "detail": f"The {feature} API is not implemented yet.",
                    }],
                },
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )

        get = post = put = patch = delete = _respond

    return NotImplementedAPIView.as_view()
