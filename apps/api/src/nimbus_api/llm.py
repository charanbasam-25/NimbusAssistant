"""One synchronous chat completion, with a local Ollama default."""

import json
import os
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass
class ChatLLM:
    model: str
    base_url: str
    api_key: str
    timeout: float = 120

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv("LLM_MODEL", "llama3.2:latest"),
            os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            os.getenv("LLM_API_KEY", ""),
        )

    def chat(self, messages: list[dict[str, str]]) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {"model": self.model, "messages": messages, "temperature": 0, "max_tokens": 240}
        request = Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                answer = json.load(response)["choices"][0]["message"]["content"]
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

    def chat(self, messages: list[dict[str, str]]) -> str:
        return self.reply
