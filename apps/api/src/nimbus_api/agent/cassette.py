"""Synthetic tool-turn record/replay with hashed requests and exact responses."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from nimbus_api.llm import ToolTurn, parse_tool_turn

CASSETTE_VERSION = 1


class ToolCassette:
    """Record synthetic fixtures only; request text is never written to disk."""

    def __init__(
        self,
        path: Path,
        mode: Literal["record", "replay"],
        model: Any = None,
        *,
        synthetic: bool = False,
    ):
        if mode == "record":
            if not synthetic or model is None:
                raise ValueError("Recording requires an explicit synthetic model fixture")
            if path.exists():
                raise FileExistsError(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            self.entries: list[dict[str, Any]] = []
        elif mode == "replay":
            if model is not None:
                raise ValueError("Replay cannot call a model")
            self.entries = [
                json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            ]
        else:
            raise ValueError("Cassette mode must be record or replay")
        self.path = path
        self.mode = mode
        self.model = model
        self.position = 0

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
        tool_choice: Literal["auto", "none", "required"] = "auto",
    ) -> ToolTurn:
        request = {
            "messages": messages,
            "tools": tools,
            "max_tokens": max_tokens,
            "tool_choice": tool_choice,
        }
        encoded = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        if self.mode == "record":
            reply = self.model.chat_with_tools(
                messages, tools, max_tokens=max_tokens, tool_choice=tool_choice
            )
            entry = {"version": CASSETTE_VERSION, "request_sha256": digest, "reply": asdict(reply)}
            with self.path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(entry, sort_keys=True) + "\n")
        else:
            if self.position >= len(self.entries):
                raise RuntimeError("Cassette is exhausted")
            entry = self.entries[self.position]
            if entry.get("version") != CASSETTE_VERSION or entry.get("request_sha256") != digest:
                raise RuntimeError("Cassette request differs from recorded request")
            raw = entry["reply"]
            reply = parse_tool_turn(
                {
                    "content": raw["content"],
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {"name": call["name"], "arguments": call["arguments"]},
                        }
                        for call in raw["tool_calls"]
                    ],
                },
                raw["finish_reason"],
            )
        self.position += 1
        return reply

    def assert_finished(self) -> None:
        if self.mode == "replay" and self.position != len(self.entries):
            raise AssertionError("Cassette has unused turns")
