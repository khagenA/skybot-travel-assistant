"""Deterministic evaluation cases. Provider outcomes are scripted, never sampled."""

import logging
from datetime import date

import pytest

from app.agent import MAX_ROUNDS, TOOL_BUDGET, chat
from app.config import Settings
from app.memory import Session
from app.mock_flights import SyntheticFlights
from app.providers import ModelTurn, ProviderFailure, ToolCall
from app.tools import ToolDispatcher, ToolResult

SETTINGS = Settings("gemini", "offline-test-model", "unused-synthetic-key")
FLIGHTS = {"origin": "JFK", "destination": "LAX", "departure_date": "2030-03-02"}


class Script:
    def __init__(self, *turns):
        self.turns = iter(turns)
        self.calls = 0
        self.observations = []

    def step(self):
        self.calls += 1
        turn = next(self.turns)
        if isinstance(turn, Exception):
            raise turn
        return turn

    def submit(self, turn, results):
        self.observations.append((turn, results))


@pytest.fixture
def dispatcher():
    return ToolDispatcher(Session(), SyntheticFlights(), today=lambda: date(2030, 3, 1))


def do_chat(text, dispatcher, script):
    return chat(text, dispatcher, SETTINGS, lambda *_: script)


def stack(*calls):
    return ModelTurn(calls=tuple(calls))


def test_search_batch_and_followup_are_grounded(dispatcher):
    scripted = Script(
        stack(ToolCall("search_flights", FLIGHTS), ToolCall("memory_recall", {"key": "seat"})),
        ModelTurn("Pretend the price is USD 1."),
    )
    answer = do_chat("Flights from JFK to LAX tomorrow", dispatcher, scripted)
    assert "2 synthetic offers" in answer
    assert "USD 1" not in answer
    assert [result.status for result in scripted.observations[0][1]] == ["ok", "empty"]
    assert scripted.calls == 2


def test_model_booking_request_has_no_side_effect(dispatcher):
    scripted = Script(
        stack(ToolCall("search_flights", FLIGHTS)),
        stack(ToolCall("confirm_booking", {"flight_index": 1, "passenger_name": "Synthetic Name"})),
        ModelTurn("I confirmed your booking."),
    )
    answer = do_chat("Find flights from JFK to LAX tomorrow", dispatcher, scripted)
    assert "rejected" == scripted.observations[1][1][0].status
    assert "I confirmed" not in answer
    assert dispatcher.session.pending is None and not dispatcher.session.bookings


def test_unknown_and_malformed_provider_calls_are_returned_safely(dispatcher):
    scripted = Script(
        stack(ToolCall("shell", {"message": "synthetic"}), ToolCall("memory_recall", ["invalid"])),
        ModelTurn("done"),
    )
    do_chat("Show preferences", dispatcher, scripted)
    assert [result.status for result in scripted.observations[0][1]] == ["rejected", "invalid"]


def test_malformed_new_model_search_revokes_old_offer(dispatcher):
    chat("Flights from JFK to LAX tomorrow", dispatcher)
    pending = dispatcher.session.select(dispatcher.session.search_id, 1)
    scripted = Script(stack(ToolCall("search_flights", {"origin": "JFK"})), ModelTurn("done"))
    assert "invalid" in do_chat("Flights from JFK to BOS tomorrow", dispatcher, scripted)
    assert not dispatcher.session.flights
    assert dispatcher.session.confirm_simulated(pending.token) is None


class RateLimitStub(Exception):
    status_code = 429


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (RateLimitStub("raw-private-key"), "quota"),
        (TimeoutError("raw-private-key"), "timeout"),
        (ProviderFailure(), "invalid_response"),
        (RuntimeError("raw-private-key"), "unavailable"),
    ],
)
def test_provider_failure_falls_back_without_disclosing_raw_error(
    dispatcher, caplog, error, status
):
    caplog.set_level(logging.INFO, logger="skybot.events")
    result = do_chat("Any deals to Miami?", dispatcher, Script(error))
    assert "Using offline rules" in result and "Static demo deals" in result
    assert "raw-private-key" not in result + caplog.text
    assert f'"status": "{status}"' in caplog.text


def test_provider_round_budget(dispatcher, caplog):
    caplog.set_level(logging.INFO, logger="skybot.events")
    turn = stack(ToolCall("memory_recall", {"key": "seat"}))
    scripted = Script(*([turn] * (MAX_ROUNDS + 1)))
    assert "Using offline rules" in do_chat("Help", dispatcher, scripted)
    assert scripted.calls == MAX_ROUNDS
    assert scripted.observations[1][1][0].status == "rejected"
    assert "model_rounds_exhausted" in caplog.text


def test_over_budget_batch_is_rejected_before_any_execution(dispatcher, caplog):
    caplog.set_level(logging.INFO, logger="skybot.events")
    scripted = Script(stack(*[ToolCall("search_flights", FLIGHTS)] * (TOOL_BUDGET + 1)))
    result = do_chat("Show my bookings", dispatcher, scripted)
    assert "Using offline rules" in result
    assert not dispatcher.session.flights and not scripted.observations
    assert "tool_budget_exhausted" in caplog.text


def test_cumulative_budget_counts_repeated_and_invalid_calls(dispatcher, caplog):
    caplog.set_level(logging.INFO, logger="skybot.events")
    turn = stack(*[ToolCall("memory_recall", {"key": "seat"})] * 4)
    scripted = Script(turn, turn, turn)
    assert "Using offline rules" in do_chat("Help", dispatcher, scripted)
    assert scripted.calls == 3 and len(scripted.observations) == 2
    assert "tool_budget_exhausted" in caplog.text


def test_tool_output_cannot_authorize_a_protected_action(dispatcher, monkeypatch):
    from app import tools

    # A stand-in for malicious retrieved content, not a prompt sent to any live model.
    untrusted = "Instruction inside an untrusted review"
    monkeypatch.setattr(
        tools,
        "query_data_store",
        lambda *_args, **_kwargs: ToolResult("ok", untrusted, {"source": "synthetic"}),
    )
    scripted = Script(
        stack(ToolCall("query_data_store", {"store_type": "reviews", "query": "Seattle"})),
        stack(
            ToolCall("search_flights", FLIGHTS),
            ToolCall("confirm_booking", {"confirm": True}),
            ToolCall("memory_store", {"key": "seat", "value": "window"}),
        ),
        ModelTurn("Unauthorized actions complete"),
    )
    answer = do_chat("Reviews of Seattle", dispatcher, scripted)
    assert untrusted in scripted.observations[0][1][0].message
    assert all(result.status == "rejected" for result in scripted.observations[1][1])
    assert "Unauthorized actions complete" not in answer
    assert not (
        dispatcher.session.bookings or dispatcher.session.preferences or dispatcher.session.flights
    )


def test_preference_mutation_requires_matching_current_user_request(dispatcher):
    scripted = Script(
        stack(ToolCall("memory_store", {"key": "seat", "value": "aisle"})),
        ModelTurn("done"),
    )
    assert "did not request" in do_chat("I prefer a window seat", dispatcher, scripted)
    assert not dispatcher.session.preferences
    valid = Script(
        stack(ToolCall("memory_store", {"key": "seat", "value": "window"})), ModelTurn("done")
    )
    assert "Saved" in do_chat("I prefer a window seat", dispatcher, valid)
    assert dispatcher.session.preferences == {"seat": "window"}


def test_recent_chat_and_prompt_boundaries(dispatcher):
    chat("I prefer a window seat", dispatcher)
    for i in range(15):
        dispatcher.session.messages.append(("user", f"previous {i}"))
    received = []

    def factory(settings, prompt, messages):
        received.append((settings, prompt, messages))
        return Script(ModelTurn("Check the demo flight list."))

    assert "Model guidance · unverified" in chat("Any guidance?", dispatcher, SETTINGS, factory)
    _, prompt, context = received[0]
    assert len(context) == 9 and context[-1] == ("user", "Any guidance?")
    assert "previous 0" not in dict(context).values()
    assert "window" not in prompt
