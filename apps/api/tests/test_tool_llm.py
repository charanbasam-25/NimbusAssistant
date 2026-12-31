"""Offline OpenAI/Ollama tool-call parsing and deterministic replay."""

import json
from io import BytesIO
from pathlib import Path

import pytest
from nimbus_api import llm as transport
from nimbus_api.agent.cassette import ToolCassette

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_kb",
            "description": "Search authorized documentation",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    }
]
MESSAGES = [{"role": "user", "content": "Find booking help"}]


def provider(monkeypatch, message, *, finish_reason="tool_calls"):
    requests = []

    def respond(request, *, timeout):
        requests.append((json.loads(request.data), request.headers, timeout))
        return BytesIO(
            json.dumps(
                {
                    "choices": [{"message": message, "finish_reason": finish_reason}],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 7,
                        "prompt_tokens_details": {"cached_tokens": 2},
                    },
                }
            ).encode()
        )

    monkeypatch.setattr(transport, "urlopen", respond)
    return requests


def test_openai_tool_call_and_followup_messages(monkeypatch):
    requests = provider(
        monkeypatch,
        {
            "content": None,
            "tool_calls": [
                {
                    "id": "call_abc",
                    "type": "function",
                    "function": {"name": "search_kb", "arguments": '{"query":"bookings"}'},
                }
            ],
        },
    )
    model = transport.ChatLLM("hosted-fixture", "https://api.openai.com/v1", "fixture-key")
    turn = model.chat_with_tools(MESSAGES, TOOLS, max_tokens=512, tool_choice="required")

    assert turn.content is None
    assert turn.tool_calls == (transport.ToolCall("call_abc", "search_kb", {"query": "bookings"}),)
    assert turn.assistant_message()["tool_calls"][0]["id"] == "call_abc"
    assert transport.tool_result_message(turn.tool_calls[0], '{"hits":[]}') == {
        "role": "tool",
        "tool_call_id": "call_abc",
        "content": '{"hits":[]}',
    }
    payload, headers, timeout = requests[0]
    assert payload["tools"] == TOOLS
    assert payload["tool_choice"] == "required"
    assert payload["max_tokens"] == 512
    assert payload["messages"] == MESSAGES
    assert headers["Authorization"] == "Bearer fixture-key"
    assert timeout == 120
    assert model.finish_reason == "tool_calls"
    assert model.usage == {"prompt_tokens": 12, "completion_tokens": 7, "cached_prompt_tokens": 2}


def test_chat_default_span_name_is_neutral(monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(transport.tracing, "_tracer", provider.get_tracer("test"))
    monkeypatch.setattr(
        transport,
        "urlopen",
        lambda request, timeout: BytesIO(
            json.dumps(
                {
                    "choices": [{"message": {"content": "Hello."}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
            ).encode()
        ),
    )

    model = transport.ChatLLM("fixture", "http://localhost", "")
    assert model.chat(MESSAGES) == "Hello."
    assert [span.name for span in exporter.get_finished_spans()] == ["llm"]


def test_ollama_compatible_object_arguments_and_missing_call_id(monkeypatch):
    requests = provider(
        monkeypatch,
        {
            "content": "I will search.",
            "tool_calls": [{"function": {"name": "search_kb", "arguments": {"query": "CMS"}}}],
        },
        finish_reason="stop",
    )
    model = transport.ChatLLM("local-fixture", "http://127.0.0.1:11434/v1", "")
    turn = model.chat_with_tools(MESSAGES, TOOLS)
    assert turn.tool_calls == (transport.ToolCall("call_0", "search_kb", {"query": "CMS"}),)
    assert turn.content == "I will search."
    assert "Authorization" not in requests[0][1]
    assert requests[0][0]["tool_choice"] == "auto"


@pytest.mark.parametrize(
    "message,finish_reason",
    [
        (
            {"content": None, "tool_calls": [{"function": {"name": "x", "arguments": "{"}}]},
            "tool_calls",
        ),
        (
            {"content": None, "tool_calls": [{"function": {"name": "x", "arguments": "[]"}}]},
            "tool_calls",
        ),
        (
            {"content": None, "tool_calls": [{"function": {"name": "", "arguments": "{}"}}]},
            "tool_calls",
        ),
        ({"content": None, "tool_calls": []}, "tool_calls"),
        (
            {"content": None, "tool_calls": [{"function": {"name": "x", "arguments": "{}"}}]},
            "length",
        ),
        (
            {
                "content": None,
                "tool_calls": [
                    {"id": "same", "function": {"name": "x", "arguments": "{}"}},
                    {"id": "same", "function": {"name": "y", "arguments": "{}"}},
                ],
            },
            "tool_calls",
        ),
    ],
)
def test_malformed_tool_completions_fail_closed(monkeypatch, message, finish_reason):
    provider(monkeypatch, message, finish_reason=finish_reason)
    model = transport.ChatLLM("fixture", "http://fixture.invalid/v1", "")
    with pytest.raises(RuntimeError, match="invalid tool completion"):
        model.chat_with_tools(MESSAGES, TOOLS)


def test_plain_chat_keeps_text_contract_and_tool_chat_accepts_text(monkeypatch):
    provider(monkeypatch, {"content": "Done.", "tool_calls": []}, finish_reason="stop")
    model = transport.ChatLLM("fixture", "http://fixture.invalid/v1", "")
    assert model.chat(MESSAGES) == "Done."
    assert model.chat_with_tools(MESSAGES, TOOLS) == transport.ToolTurn("Done.", (), "stop")


def test_scripted_fake_and_cassette_record_replay(tmp_path):
    scripted = transport.FakeToolLLM(
        [
            transport.ToolTurn(
                None, (transport.ToolCall("c1", "search_kb", {"query": "CMS"}),), "tool_calls"
            ),
            transport.ToolTurn("Found the guide.", (), "stop"),
        ]
    )
    path = tmp_path / "synthetic-tools.jsonl"
    recorded = ToolCassette(path, "record", scripted, synthetic=True)
    first = recorded.chat_with_tools(MESSAGES, TOOLS)
    followup = MESSAGES + [
        first.assistant_message(),
        transport.tool_result_message(first.tool_calls[0], "1 guide"),
    ]
    second = recorded.chat_with_tools(followup, TOOLS)
    assert second.content == "Found the guide."
    assert len(scripted.calls) == 2
    assert "Find booking help" not in path.read_text(encoding="utf-8")

    replay = ToolCassette(path, "replay")
    assert replay.chat_with_tools(MESSAGES, TOOLS) == first
    assert replay.chat_with_tools(followup, TOOLS) == second
    replay.assert_finished()
    with pytest.raises(RuntimeError, match="exhausted"):
        replay.chat_with_tools(followup, TOOLS)


def test_cassette_rejects_mismatched_request_and_unsafe_recording(tmp_path):
    path = tmp_path / "fixture.jsonl"
    fake = transport.FakeToolLLM([transport.ToolTurn("Done.", (), "stop")])
    with pytest.raises(ValueError, match="synthetic"):
        ToolCassette(path, "record", fake)
    ToolCassette(path, "record", fake, synthetic=True).chat_with_tools(MESSAGES, TOOLS)
    with pytest.raises(FileExistsError):
        ToolCassette(path, "record", fake, synthetic=True)
    replay = ToolCassette(path, "replay")
    with pytest.raises(RuntimeError, match="differs"):
        replay.chat_with_tools([{"role": "user", "content": "Different"}], TOOLS)


def test_committed_synthetic_cassette_replays_without_a_model():
    path = Path(__file__).with_name("cassettes") / "tool-roundtrip.jsonl"
    replay = ToolCassette(path, "replay")
    first = replay.chat_with_tools(MESSAGES, TOOLS)
    assert first.tool_calls == (transport.ToolCall("c1", "search_kb", {"query": "CMS"}),)
    followup = MESSAGES + [
        first.assistant_message(),
        transport.tool_result_message(first.tool_calls[0], "1 guide"),
    ]
    assert replay.chat_with_tools(followup, TOOLS).content == "Found the guide."
    replay.assert_finished()


def test_legacy_payload_bytes_unchanged(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    model = transport.ChatLLM("gpt-4.1-mini", "https://fixture.invalid", "")
    expected = {
        "model": model.model,
        "messages": MESSAGES,
        "temperature": 0,
        "max_tokens": 240,
        "tools": TOOLS,
        "tool_choice": "required",
    }

    def respond(request, *, timeout):
        assert request.data == json.dumps(expected).encode()
        return BytesIO(b'{"choices":[{"message":{"content":"ok"},"finish_reason":"stop"}]}')

    monkeypatch.setattr(transport, "urlopen", respond)
    model.chat_with_tools(MESSAGES, TOOLS, tool_choice="required")


@pytest.mark.parametrize(("effort", "expected"), [(None, "none"), ("low", "low")])
def test_gpt5_payload_and_reasoning_usage(monkeypatch, effort, expected):
    if effort is None:
        monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    else:
        monkeypatch.setenv("LLM_REASONING_EFFORT", effort)
    model = transport.ChatLLM("gpt-5.4-mini-2026-03-17", "https://fixture.invalid", "")
    annotations = {}
    monkeypatch.setattr(
        transport.tracing, "annotate", lambda span, **fields: annotations.update(fields)
    )

    def respond(request, *, timeout):
        assert json.loads(request.data) == {
            "model": model.model,
            "messages": MESSAGES,
            **({"temperature": 0} if expected == "none" else {}),
            "max_completion_tokens": 96,
            "reasoning_effort": expected,
        }
        return BytesIO(
            json.dumps(
                {
                    "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                    "usage": {
                        "completion_tokens": 12,
                        "completion_tokens_details": {"reasoning_tokens": 7},
                    },
                }
            ).encode()
        )

    monkeypatch.setattr(transport, "urlopen", respond)
    assert model.chat(MESSAGES, max_tokens=96) == "ok"
    assert model.usage == {"completion_tokens": 12, "reasoning_tokens": 7}
    assert annotations["llm.token_count.reasoning"] == 7
