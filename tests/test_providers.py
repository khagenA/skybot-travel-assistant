"""Real SDK request types with fake transport-boundary replies."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import openai
import pytest
from google import genai
from google.genai import types

from app.config import Settings
from app.providers import Gemini, OpenAIChat, ProviderFailure
from app.tools import ToolResult


def test_gemini_native_schema_and_tool_response_pairing(monkeypatch):
    model_content = types.Content(
        role="model",
        parts=[
            types.Part(thought=True, text="private thought sample"),
            types.Part(
                function_call=types.FunctionCall(
                    name="memory_recall",
                    args={"key": "seat"},
                    id="call-a",
                )
            ),
            types.Part(
                function_call=types.FunctionCall(
                    name="memory_recall",
                    args={"key": "budget"},
                    id="call-b",
                )
            ),
        ],
    )
    generate = Mock(
        side_effect=[
            types.GenerateContentResponse(
                candidates=[
                    types.Candidate(content=model_content, finish_reason=types.FinishReason.STOP),
                ]
            ),
            types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(
                            role="model",
                            parts=[types.Part(text="Final result")],
                        ),
                        finish_reason=types.FinishReason.STOP,
                    ),
                ]
            ),
        ]
    )
    client = Mock(return_value=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    monkeypatch.setattr(genai, "Client", client)
    provider = Gemini(
        Settings("gemini", "stub-model", "fake-key"), "system", [("user", "question")]
    )
    turn = provider.step()
    assert len(turn.calls) == 2 and "private" not in turn.text
    config = generate.call_args.kwargs["config"]
    assert config.automatic_function_calling.disable
    names = [item.name for item in config.tools[0].function_declarations]
    assert "search_flights" in names and "confirm_booking" not in names
    provider.submit(turn, [ToolResult("empty", "No seat"), ToolResult("ok", "Budget fixture")])
    assert provider.step().text == "Final result"
    call = generate.call_args.kwargs
    assert call["model"] == "stub-model"
    assert call["contents"][-2] == model_content
    responses = [part.function_response for part in call["contents"][-1].parts]
    assert [response.id for response in responses] == ["call-a", "call-b"]
    assert responses[0].response["tool_data"]["status"] == "empty"
    assert client.call_args.kwargs["http_options"].timeout == 12000


def test_openai_native_tool_response_preserves_call_id_and_invalid_json(monkeypatch):
    calls = [
        SimpleNamespace(
            id="one",
            type="function",
            function=SimpleNamespace(name="memory_recall", arguments='{"key":"seat"}'),
        ),
        SimpleNamespace(
            id="two", type="function", function=SimpleNamespace(name="memory_recall", arguments="{")
        ),
    ]
    first = SimpleNamespace(
        message=SimpleNamespace(content=None, tool_calls=calls, refusal=None),
        finish_reason="tool_calls",
    )
    final = SimpleNamespace(
        message=SimpleNamespace(content="Final", tool_calls=None, refusal=None),
        finish_reason="stop",
    )
    invocations = []

    def create(**kwargs):
        invocations.append(deepcopy(kwargs))
        return SimpleNamespace(choices=[first if len(invocations) == 1 else final])

    client = Mock(
        return_value=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )
    )
    monkeypatch.setattr(openai, "OpenAI", client)
    provider = OpenAIChat(
        Settings("openai", "stub-model", "fake-key"), "system", [("user", "question")]
    )
    turn = provider.step()
    assert [call.arguments for call in turn.calls] == [{"key": "seat"}, None]
    provider.submit(
        turn, [ToolResult("empty", "No seat"), ToolResult("invalid", "Invalid arguments")]
    )
    assert provider.step().text == "Final"
    assert [row["tool_call_id"] for row in invocations[1]["messages"][-2:]] == ["one", "two"]
    assert all(tool["function"]["strict"] for tool in invocations[1]["tools"])
    assert invocations[1]["tool_choice"] == "auto" and invocations[1]["model"] == "stub-model"
    assert client.call_args.kwargs["max_retries"] == 0


def test_missing_gemini_candidates_are_an_explicit_provider_failure(monkeypatch):
    generate = Mock(return_value=types.GenerateContentResponse())
    monkeypatch.setattr(
        genai,
        "Client",
        Mock(return_value=SimpleNamespace(models=SimpleNamespace(generate_content=generate))),
    )
    provider = Gemini(Settings("gemini", "stub-model", "fake-key"), "system", [])
    with pytest.raises(ProviderFailure, match="invalid_response"):
        provider.step()
