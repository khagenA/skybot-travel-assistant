"""Regression coverage for search, data stores, session state, and booking."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest

from app.agent import chat
from app.config import read_settings
from app.debug import event
from app.memory import DEMO_PASSENGER, Session
from app.mock_flights import SIMULATED, SyntheticFlights
from app.tools import ToolDispatcher, search_flights

TODAY = date(2030, 3, 1)
REQUEST = {"origin": "JFK", "destination": "LAX", "departure_date": "2030-03-02"}


@pytest.fixture
def tools():
    return ToolDispatcher(Session(), SyntheticFlights(), today=lambda: TODAY)


def search(tools, **changes):
    return tools.run("search_flights", REQUEST | changes, search_allowed=True)


def test_synthetic_inventory_normalizes_and_sorts(tools):
    result = search(tools, origin="  jfk", destination="lax ")
    assert result.status == "ok"
    first, second = result.data["flights"]
    assert first["source"] == second["source"] == SIMULATED
    assert 0 < first["price_cents"] < second["price_cents"]
    assert first["date"] == "2030-03-02"
    assert all(offer["seats_available"] > 0 for offer in (first, second))
    assert (first["origin"], first["destination"]) == ("JFK", "LAX")
    assert re.search(r"1\..*USD.*demo seats", tools.session.flights[0].display(1))


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"origin": "J4"}, "three-letter"),
        ({"destination": "ZZZ"}, "outside"),
        ({"destination": "JFK"}, "different"),
        ({"departure_date": "2030/03/02"}, "YYYY-MM-DD"),
        ({"departure_date": "2030-02-30"}, "YYYY-MM-DD"),
        ({"departure_date": "2030-02-28"}, "next 365"),
        ({"departure_date": "2031-03-02"}, "next 365"),
        ({"departure_date": "20300302"}, "YYYY-MM-DD"),
    ],
)
def test_bad_search_clears_previous_offer_and_confirmation(tools, changes, expected):
    search(tools)
    pending = tools.session.select(tools.session.search_id, 1)
    result = search(tools, **changes)
    assert result.status == "invalid" and expected in result.message
    assert not tools.session.flights and not tools.session.pending
    assert tools.session.confirm_simulated(pending.token) is None


def test_empty_route_does_not_reuse_flights(tools):
    search(tools)
    old_search = tools.session.search_id
    assert search(tools, destination="BOS").status == "empty"
    assert not tools.session.flights
    assert tools.session.select(old_search, 1) is None


def test_new_search_wins_over_delayed_results(tools):
    old_search = tools.session.start_search()
    assert search(tools).status == "ok"
    assert not tools.session.publish_search(old_search, ())
    assert len(tools.session.flights) == 2


def test_adapter_failure_is_safe(tools, caplog):
    class BrokenInventory:
        def search_flights(self, *_args):
            raise TimeoutError("PRIVATE_TOKEN_SHOULD_NOT_APPEAR")

    search(tools)
    result = search_flights(tools.session, BrokenInventory(), **REQUEST, today=TODAY)
    assert result.status == "unavailable" and not tools.session.flights
    assert "PRIVATE_TOKEN" not in caplog.text + result.message


@pytest.mark.parametrize("index", [0, 3, -1, "1", True, None])
def test_invalid_selection(tools, index):
    search(tools)
    assert tools.session.select(tools.session.search_id, index) is None
    assert not tools.session.bookings


def test_selection_change_revokes_old_confirmation(tools):
    search(tools)
    current = tools.session.search_id
    first = tools.session.select(current, 1)
    second = tools.session.select(current, 2)
    assert tools.session.confirm_simulated(first.token) is None
    assert tools.session.confirm_simulated(second.token).offer == second.offer


def test_explicit_confirmation_is_stable_and_idempotent(tools):
    search(tools)
    assert tools.session.confirm_simulated("invalid") is None
    pending = tools.session.select(tools.session.search_id, 1)
    with ThreadPoolExecutor(max_workers=4) as executor:
        repeated = list(executor.map(tools.session.confirm_simulated, [pending.token] * 4))
    assert len(tools.session.bookings) == 1 and len(set(repeated)) == 1
    booking = repeated[0]
    assert UUID(booking.reference.removeprefix("DEMO-")).version == 4
    assert booking.passenger == DEMO_PASSENGER
    assert tools.session.routes["JFK → LAX"] == 1
    tools.session.select(tools.session.search_id, 2)
    again = tools.session.select(tools.session.search_id, 1)
    assert tools.session.confirm_simulated(again.token) == booking


def test_booking_history_and_preferences_are_isolated(tools):
    search(tools)
    pending = tools.session.select(tools.session.search_id, 1)
    booking = tools.session.confirm_simulated(pending.token)
    other = ToolDispatcher(Session(), SyntheticFlights(), today=lambda: TODAY)
    search(other)
    other.session.select(other.session.search_id, 1)
    assert other.session.confirm_simulated(pending.token) is None
    assert chat("Show my bookings", other) == "This session has no simulated bookings."
    assert "1 simulated booking" in chat("Show my bookings", tools)
    assert booking.reference not in chat("Show my bookings", tools)
    assert "Saved" in chat("I prefer a window seat", tools)
    assert "window" in chat("What is my seat preference?", tools)
    assert "No seat preference" in chat("What is my seat preference?", other)
    assert not other.session.routes


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Any deals to Miami?", "Static demo deals"),
        ("Show me reviews of Seattle", "Demo review"),
        ("Reviews of Tokyo", "No synthetic reviews"),
        ("Find flights from New York to Los Angeles tomorrow", "2 synthetic offers"),
        ("Find flights from JFK to BOG tomorrow", "outside"),
        ("Find flights from JFK to LAX on 2030-04-31", "valid date"),
        ("Find flights from JFK to LAX next Friday", "valid date"),
        ("Book it now", "confirmation button"),
        ("Book flight 2", "confirmation button"),
    ],
)
def test_keyless_chat_examples(tools, message, expected):
    assert expected in chat(message, tools)


def test_date_followup_reuses_current_route(tools):
    assert "2 synthetic offers" in chat("Flights from JFK to LAX today", tools)
    assert "2030-03-01" in tools.session.flights[0].id
    assert "2 synthetic offers" in chat("Make that tomorrow", tools)
    assert "2030-03-02" in tools.session.flights[0].id


@pytest.mark.parametrize(
    ("args", "status"),
    [
        ({"key": "seat"}, "invalid"),
        ({"key": "seat", "extra": "x"}, "invalid"),
        ({"key": 1}, "invalid"),
        ({"key": "x" * 141}, "invalid"),
        ([], "invalid"),
    ],
)
def test_malformed_tool_contracts(tools, args, status):
    assert tools.run("memory_store", args).status == status
    assert not tools.session.preferences


def test_unknown_tool_and_unconfirmed_booking_blocked(tools):
    search(tools)
    tools.session.select(tools.session.search_id, 1)
    assert tools.run("confirm_booking", {"flight_index": "1"}).status == "rejected"
    assert tools.run("unknown", {}).status == "rejected"
    assert not tools.session.bookings


def test_privacy_safe_logs(caplog):
    caplog.set_level(logging.INFO, logger="skybot.events")
    event("tool_selected", tool="private-passenger-name", provider="credential", status="secret")
    event("private question")
    assert '"event": "tool_selected"' in caplog.text
    assert all(word not in caplog.text for word in ("private", "credential", "secret"))


def test_offline_ignores_credentials_and_test_disables_opt_in(tools):
    env = {"GEMINI_API_KEY": "synthetic", "OPENAI_API_KEY": "synthetic"}
    assert read_settings(env).provider is None
    assisted = env | {"SKYBOT_MODE": "llm", "SKYBOT_PROVIDER": "openai", "SKYBOT_MODEL": "stub"}
    assert read_settings(assisted).provider == "openai"
    settings = read_settings(assisted | {"APP_ENV": "test"})
    assert settings.provider is None
    assert "synthetic" not in repr(read_settings(assisted))

    def unexpected(*_args):
        pytest.fail("Provider factory called in offline mode")

    assert "synthetic offers" in chat("Flights JFK to LAX tomorrow", tools, settings, unexpected)


@pytest.mark.parametrize(
    "env",
    [
        {"SKYBOT_MODE": "unknown"},
        {"SKYBOT_MODE": "llm", "SKYBOT_PROVIDER": "unknown"},
        {"SKYBOT_MODE": "llm", "SKYBOT_PROVIDER": "gemini", "SKYBOT_MODEL": "stub"},
        {"SKYBOT_MODE": "llm", "SKYBOT_PROVIDER": "openai", "SKYBOT_MODEL": "bad model"},
    ],
)
def test_incomplete_provider_config_stays_offline(env):
    settings = read_settings(env)
    assert settings.provider is None and settings.notice


def test_dotenv_path_is_local_to_the_app(monkeypatch):
    from app import config

    calls = []
    monkeypatch.chdir(Path(config.__file__).parent)
    monkeypatch.setattr(config, "load_dotenv", lambda **kwargs: calls.append(kwargs))
    assert read_settings().provider is None
    assert calls == [
        {
            "dotenv_path": Path(config.__file__).resolve().parents[1] / ".env",
            "override": False,
        }
    ]
