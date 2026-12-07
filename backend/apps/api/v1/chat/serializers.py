"""Serializers for the AI chat endpoint."""
from __future__ import annotations

from rest_framework import serializers

from apps.decisions.services.conversation_store import (
    InvalidConversationId,
    normalize_conversation_id,
)

MAX_MESSAGE_LEN = 2000


class ChatRequestSerializer(serializers.Serializer):
    """Validated chat request. `context` is a free-form object with optional
    page context (origin, destination, commodity, cargo_quantity, ...)."""

    message = serializers.CharField(
        max_length=MAX_MESSAGE_LEN, trim_whitespace=True, allow_blank=False
    )
    conversation_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True
    )
    context = serializers.DictField(required=False)

    def validate_conversation_id(self, value: str) -> str:
        if not value:
            return ""
        try:
            return normalize_conversation_id(value)
        except InvalidConversationId as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_message(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("message cannot be empty.")
        return value


class ChatResponseSerializer(serializers.Serializer):
    """Documented shape of a chat answer (see ChatResult.to_dict)."""

    conversation_id = serializers.CharField()
    answer = serializers.CharField()
    sources = serializers.ListField(child=serializers.CharField())
    data_used = serializers.ListField(child=serializers.CharField())
    confidence = serializers.FloatField(allow_null=True)


class ChatResetResponseSerializer(serializers.Serializer):
    conversation_id = serializers.CharField()
    reset = serializers.BooleanField()
