"""One synchronous chat completion, with a local Ollama default."""

import json
import os
from dataclasses import dataclass, field
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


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

    def chat(self, messages: list[dict[str, str]], *, max_tokens: int | None = None) -> str:
        self.usage = {}
        self.finish_reason = None
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
        }
        if self.response_format is not None:
            payload["response_format"] = self.response_format
        request = Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                completion = json.load(response)
                choice = completion["choices"][0]
                answer = choice["message"]["content"]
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
        except HTTPError as error:
            raise RuntimeError(f"Chat service returned HTTP {error.code}") from error
        except (URLError, TimeoutError) as error:
            raise RuntimeError("Chat service unavailable or timed out") from error
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise RuntimeError("Chat service returned an invalid completion") from error
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("Chat service returned an empty answer")
        return answer.strip()


@dataclass
class FakeLLM:
    reply: str
    model: str = "fake"

    def chat(self, messages: list[dict[str, str]], *, max_tokens: int | None = None) -> str:
        return self.reply
