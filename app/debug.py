"""Allowlisted operational events. No message, argument, or provider payload is logged."""

import json
import logging
from datetime import UTC, datetime

LOGGER = logging.getLogger("skybot.events")

EVENTS = frozenset(
    {
        "session_initialized",
        "session_reset",
        "search_started",
        "search_completed",
        "tool_selected",
        "tool_completed",
        "invalid_arguments",
        "provider_selected",
        "provider_error",
        "fallback_activated",
        "confirmation_requested",
        "confirmation_rejected",
        "booking_completed",
        "booking_reused",
        "tool_budget_exhausted",
        "model_rounds_exhausted",
        "application_error",
    }
)
PROVIDERS = frozenset({"gemini", "openai", "offline"})
TOOLS = frozenset({"search_flights", "query_data_store", "memory_store", "memory_recall"})
STATUSES = frozenset(
    {"ok", "empty", "invalid", "rejected", "timeout", "quota", "unavailable", "invalid_response"}
)


def configure_logging() -> None:
    if not LOGGER.handlers:
        handler = logging.StreamHandler()
        LOGGER.addHandler(handler)
        LOGGER.setLevel(logging.INFO)
        LOGGER.propagate = False


def event(
    name: str,
    *,
    provider: str | None = None,
    tool: str | None = None,
    status: str | None = None,
    count: int | None = None,
) -> None:
    if name not in EVENTS:
        return
    record: dict[str, str | int] = {"timestamp": datetime.now(UTC).isoformat(), "event": name}
    if provider in PROVIDERS:
        record["provider"] = provider
    if tool in TOOLS:
        record["tool"] = tool
    if status in STATUSES:
        record["status"] = status
    if type(count) is int and 0 <= count <= 1000:
        record["count"] = count
    LOGGER.info("%s", json.dumps(record))
