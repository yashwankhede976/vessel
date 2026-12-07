"""Bounded conversation memory for the chatbot, built on Django's cache.

Why the cache framework instead of module-level dicts:
  * bounded - entries expire (TTL) and the cache backend caps its size, so an
    attacker minting conversation ids cannot grow memory without limit;
  * shared - when CACHE_URL points at a shared backend (file/db/Redis) every
    gunicorn worker sees the same conversations; a per-process dict does not;
  * thread-safe - the cache backends do their own locking.

Conversation ids are capability tokens: only well-formed UUIDs are accepted, so
an id cannot be guessed or chosen to collide with someone else's.
"""
from __future__ import annotations

import uuid
from typing import Optional

from django.conf import settings
from django.core.cache import cache

#: Conversation lifetime since last activity (seconds).
DEFAULT_TTL_SECONDS = 60 * 60
#: Turns (user + assistant messages) kept per conversation.
MAX_TURNS = 20

_PREFIX = "vessel:chat:"


class InvalidConversationId(ValueError):
    """The supplied conversation id is not a UUID."""


def normalize_conversation_id(value: Optional[str]) -> str:
    """Return the canonical UUID string, or raise InvalidConversationId."""
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError) as exc:
        raise InvalidConversationId("conversation_id must be a UUID.") from exc


def _ttl() -> int:
    return int(getattr(settings, "CHAT_CONVERSATION_TTL", DEFAULT_TTL_SECONDS))


def _key(conversation_id: str) -> str:
    return _PREFIX + conversation_id


def load(conversation_id: str) -> dict:
    """Return the conversation state: {"turns": [...], "lane": dict | None}."""
    state = cache.get(_key(conversation_id))
    if not isinstance(state, dict):
        return {"turns": [], "lane": None}
    state.setdefault("turns", [])
    state.setdefault("lane", None)
    return state


def save(conversation_id: str, state: dict) -> None:
    """Persist state, trimming old turns and refreshing the TTL."""
    turns = state.get("turns", [])
    if len(turns) > MAX_TURNS:
        del turns[: len(turns) - MAX_TURNS]
    cache.set(_key(conversation_id), state, timeout=_ttl())


def reset(conversation_id: str) -> None:
    cache.delete(_key(conversation_id))
