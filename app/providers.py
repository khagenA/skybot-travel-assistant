"""Native SDK adapters. Each instance owns a single turn's provider conversation."""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from app.config import Settings
from app.tools import TOOL_DEFINITIONS, ToolResult, tool_schema

REQUEST_TIMEOUT = 12


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: object
    call_id: str | None = None


@dataclass(frozen=True)
class ModelTurn:
    text: str = ""
    calls: tuple[ToolCall, ...] = ()
    native: object = None


class Provider(Protocol):
    def step(self) -> ModelTurn: ...

    def submit(self, turn: ModelTurn, results: Sequence[ToolResult]) -> None: ...


class ProviderFailure(Exception):
    def __init__(self, status: str = "invalid_response") -> None:
        super().__init__(status)
        self.status = status


def provider_error(error: Exception) -> str:
    if isinstance(error, ProviderFailure):
        return error.status
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    if status == 429:
        return "quota"
    if (
        status in (408, 504)
        or isinstance(error, TimeoutError)
        or "timeout" in type(error).__name__.lower()
    ):
        return "timeout"
    return "unavailable"


class Gemini:
    def __init__(self, settings: Settings, prompt: str, messages: list[tuple[str, str]]) -> None:
        from google import genai
        from google.genai import types

        self.types = types
        self.model = settings.model
        self.client = genai.Client(
            api_key=settings.api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT * 1000, retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )
        self.contents = [
            types.Content(
                role="model" if role == "assistant" else "user", parts=[types.Part(text=text)]
            )
            for role, text in messages
        ]
        self.config = types.GenerateContentConfig(
            system_instruction=prompt,
            tools=[
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=name, description=spec[0], parameters_json_schema=tool_schema(name)
                        )
                        for name, spec in TOOL_DEFINITIONS.items()
                    ]
                )
            ],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=1024,
        )

    def step(self) -> ModelTurn:
        response = self.client.models.generate_content(
            model=self.model, contents=self.contents, config=self.config
        )
        if not response.candidates:
            raise ProviderFailure()
        candidate = response.candidates[0]
        content = candidate.content
        if not content or not content.parts or candidate.finish_reason not in (None, "STOP"):
            raise ProviderFailure()
        calls = tuple(
            ToolCall(
                part.function_call.name or "", part.function_call.args or {}, part.function_call.id
            )
            for part in content.parts
            if part.function_call
        )
        text = "".join(part.text for part in content.parts if part.text and not part.thought)
        return ModelTurn(text, calls, content)

    def submit(self, turn: ModelTurn, results: Sequence[ToolResult]) -> None:
        types = self.types
        self.contents.append(turn.native)
        self.contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=call.call_id, name=call.name, response={"tool_data": asdict(result)}
                        )
                    )
                    for call, result in zip(turn.calls, results, strict=True)
                ],
            )
        )


class OpenAIChat:
    def __init__(self, settings: Settings, prompt: str, messages: list[tuple[str, str]]) -> None:
        from openai import OpenAI

        self.model = settings.model
        self.client = OpenAI(api_key=settings.api_key, timeout=REQUEST_TIMEOUT, max_retries=0)
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": prompt}]
        self.messages.extend({"role": role, "content": text} for role, text in messages)
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": spec[0],
                    "parameters": tool_schema(name),
                    "strict": True,
                },
            }
            for name, spec in TOOL_DEFINITIONS.items()
        ]

    def step(self) -> ModelTurn:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            tools=self.tools,
            tool_choice="auto",
            max_completion_tokens=1024,
        )
        if not response.choices:
            raise ProviderFailure()
        choice = response.choices[0]
        message = choice.message
        if message.refusal or choice.finish_reason not in ("stop", "tool_calls"):
            raise ProviderFailure()
        calls = []
        ids = set()
        for call in message.tool_calls or []:
            if call.type != "function" or not call.id or call.id in ids:
                raise ProviderFailure()
            ids.add(call.id)
            raw = call.function.arguments
            try:
                arguments = json.loads(raw) if len(raw) <= 4096 else None
            except (ValueError, RecursionError):
                arguments = None
            calls.append(ToolCall(call.function.name, arguments, call.id))
        return ModelTurn(message.content or "", tuple(calls), message)

    def submit(self, turn: ModelTurn, results: Sequence[ToolResult]) -> None:
        self.messages.append(
            {
                "role": "assistant",
                "content": turn.native.content,
                "tool_calls": [
                    {
                        "id": item.id,
                        "type": "function",
                        "function": {
                            "name": item.function.name,
                            "arguments": item.function.arguments,
                        },
                    }
                    for item in turn.native.tool_calls
                ],
            }
        )
        self.messages.extend(
            {
                "role": "tool",
                "tool_call_id": call.call_id,
                "content": json.dumps({"tool_data": asdict(result)}),
            }
            for call, result in zip(turn.calls, results, strict=True)
        )


def open_provider(settings: Settings, prompt: str, messages: list[tuple[str, str]]) -> Provider:
    if settings.provider == "gemini":
        return Gemini(settings, prompt, messages)
    if settings.provider == "openai":
        return OpenAIChat(settings, prompt, messages)
    raise ProviderFailure("unavailable")
