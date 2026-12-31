"""One synchronous chat completion, with a local Ollama default."""

import inspect
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from nimbus_api import tracing


def chat_with_span(llm, messages, span_name, **options):
    """Name real client spans while keeping lightweight test clients compatible."""
    parameters = inspect.signature(llm.chat).parameters
    if "span_name" in parameters:
        options["span_name"] = span_name
    return llm.chat(messages, **options)


def chat_with_tools_span(llm, messages, tools, span_name, **options):
    """Name tool completion spans when supported by the supplied client."""
    parameters = inspect.signature(llm.chat_with_tools).parameters
    if "span_name" in parameters:
        options["span_name"] = span_name
    return llm.chat_with_tools(messages, tools, **options)


class ChatServiceError(RuntimeError):
    """The configured chat service failed to return a usable completion."""


@contextmanager
def temporary_response_format(llm, response_format):
    """Scope a structured completion to one operation on a shared client."""
    previous = getattr(llm, "response_format", None)
    llm.response_format = response_format
    try:
        yield
    finally:
        llm.response_format = previous


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]

    def as_api_call(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": json.dumps(self.arguments)},
        }


@dataclass(frozen=True)
class ToolTurn:
    content: str | None
    tool_calls: tuple[ToolCall, ...]
    finish_reason: str | None = None

    def assistant_message(self) -> dict[str, Any]:
        message: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            message["tool_calls"] = [call.as_api_call() for call in self.tool_calls]
        return message


def tool_result_message(call: ToolCall, result: str) -> dict[str, str]:
    return {"role": "tool", "tool_call_id": call.id, "content": result}


def parse_tool_turn(message: dict[str, Any], finish_reason: str | None = None) -> ToolTurn:
    """Normalize OpenAI-compatible and Ollama argument shapes; never run tools here."""
    if not isinstance(message, dict):
        raise TypeError("Tool completion has no assistant message")
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        raise ValueError("Tool completion content must be text or null")
    raw_calls = message.get("tool_calls", [])
    if raw_calls is None:
        raw_calls = []
    if not isinstance(raw_calls, list):
        raise TypeError("Tool calls must be a list")
    calls = []
    seen_ids = set()
    for index, raw in enumerate(raw_calls):
        if not isinstance(raw, dict) or raw.get("type", "function") != "function":
            raise ValueError("Unsupported tool call")
        function = raw.get("function")
        if not isinstance(function, dict):
            raise TypeError("Tool call has no function")
        name = function.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tool call has no function name")
        call_id = raw.get("id")
        if call_id is None:
            call_id = f"call_{index}"
        if not isinstance(call_id, str) or not call_id.strip() or call_id in seen_ids:
            raise ValueError("Tool call ID is invalid or duplicated")
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as error:
                raise ValueError("Tool arguments are malformed JSON") from error
        if not isinstance(arguments, dict):
            raise TypeError("Tool arguments must be a JSON object")
        seen_ids.add(call_id)
        calls.append(ToolCall(call_id, name, arguments))
    if finish_reason == "length":
        raise ValueError("Tool completion was truncated")
    if finish_reason == "tool_calls" and not calls:
        raise ValueError("Tool-call finish reason has no calls")
    if not calls and (content is None or not content.strip()):
        raise ValueError("Tool completion has no content or calls")
    return ToolTurn(content, tuple(calls), finish_reason)


@dataclass
class ChatLLM:
    model: str
    base_url: str
    api_key: str = field(repr=False)
    timeout: float = 120
    max_tokens: int = 240
    response_format: dict | None = None
    finish_reason: str | None = field(default=None, init=False)
    usage: dict[str, int] = field(default_factory=dict, init=False)

    @classmethod
    def from_env(cls):
        base_url = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
        key = os.getenv("LLM_API_KEY", "")
        if not key and base_url == "https://api.openai.com/v1":
            key = os.getenv("OPENAI_API_KEY", "")
        return cls(
            os.getenv("LLM_MODEL", "llama3.2:latest"),
            base_url,
            key,
        )

    def _complete(self, messages, *, span_name="llm", **options):
        model = self.model
        effort = os.getenv("LLM_REASONING_EFFORT", "none")
        if span_name == "llm.router":
            model = os.getenv("ROUTER_MODEL") or model
            effort = os.getenv("ROUTER_REASONING_EFFORT") or effort
        with tracing.span(span_name, "LLM", **{"llm.model_name": model}) as current:
            started = perf_counter()
            try:
                return self._request_completion(messages, model=model, effort=effort, **options)
            finally:
                tracing.annotate(
                    current,
                    **{
                        "llm.duration_ms": (perf_counter() - started) * 1000,
                        "llm.token_count.prompt": self.usage.get("prompt_tokens"),
                        "llm.token_count.completion": self.usage.get("completion_tokens"),
                        "llm.token_count.reasoning": self.usage.get("reasoning_tokens"),
                        "llm.token_count.total": self.usage.get("total_tokens"),
                        "llm.finish_reason": self.finish_reason,
                    },
                )

    def _request_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str,
        effort: str,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Literal["auto", "none", "required"] = "auto",
    ) -> dict[str, Any]:
        self.usage = {}
        self.finish_reason = None
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        is_gpt5 = model.startswith("gpt-5")
        token_field = "max_completion_tokens" if is_gpt5 else "max_tokens"
        payload = {
            "model": model,
            "messages": messages,
        }
        if not is_gpt5 or effort == "none":
            payload["temperature"] = 0
        payload[token_field] = self.max_tokens if max_tokens is None else max_tokens
        if is_gpt5:
            payload["reasoning_effort"] = effort
        if self.response_format is not None:
            payload["response_format"] = self.response_format
        if tools is not None:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        request = Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                completion = json.load(response)
                choice = completion["choices"][0]
                message = choice["message"]
                self.finish_reason = choice.get("finish_reason")
                usage = completion.get("usage")
                if not isinstance(usage, dict):
                    usage = {}
                self.usage = {
                    k: usage[k]
                    for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                    if isinstance(usage.get(k), int)
                }
                details = usage.get("prompt_tokens_details")
                cached = details.get("cached_tokens") if isinstance(details, dict) else None
                if isinstance(cached, int):
                    self.usage["cached_prompt_tokens"] = cached
                details = usage.get("completion_tokens_details")
                reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
                if isinstance(reasoning, int):
                    self.usage["reasoning_tokens"] = reasoning
                if not isinstance(message, dict):
                    raise TypeError("Chat service returned an invalid assistant message")
        except HTTPError as error:
            raise ChatServiceError(f"Chat service returned HTTP {error.code}") from error
        except (URLError, TimeoutError) as error:
            raise ChatServiceError("Chat service unavailable or timed out") from error
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ChatServiceError("Chat service returned an invalid completion") from error
        return message

    def chat(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None, span_name="llm"
    ) -> str:
        message = self._complete(messages, span_name=span_name, max_tokens=max_tokens)
        answer = message.get("content")
        if not isinstance(answer, str) or not answer.strip():
            raise ChatServiceError("Chat service returned an empty answer")
        return answer.strip()

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
        tool_choice: Literal["auto", "none", "required"] = "auto",
        span_name: str = "llm",
    ) -> ToolTurn:
        if not tools:
            raise ValueError("Tool definitions are required")
        message = self._complete(
            messages,
            max_tokens=max_tokens,
            tools=tools,
            tool_choice=tool_choice,
            span_name=span_name,
        )
        try:
            return parse_tool_turn(message, self.finish_reason)
        except (TypeError, ValueError) as error:
            raise ChatServiceError("Chat service returned an invalid tool completion") from error


@dataclass
class FakeToolLLM:
    """Script deterministic agent turns without a model or external service."""

    turns: list[ToolTurn]
    calls: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = field(default_factory=list)
    model: str = "fake"

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
        tool_choice: Literal["auto", "none", "required"] = "auto",
    ) -> ToolTurn:
        if not self.turns:
            raise RuntimeError("Fake tool script is exhausted")
        self.calls.append((messages, tools))
        return self.turns.pop(0)


@dataclass
class FakeLLM:
    reply: str
    model: str = "fake"

    def chat(self, messages: list[dict[str, str]], *, max_tokens: int | None = None) -> str:
        return self.reply
