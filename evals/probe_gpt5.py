"""Probe Chat Completions with synthetic inputs. Print metadata only."""

import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MODELS = ("gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05")
SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


def probe(model, options):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Return ok as true. Use the tool if supplied."}],
        **options,
    }
    key = os.environ["OPENAI_API_KEY"]
    request = Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
            return {
                "status": response.status,
                "finish_reason": result["choices"][0]["finish_reason"],
                "usage": result.get("usage"),
            }
    except HTTPError as error:
        message = json.load(error)["error"]["message"]
        return {"status": error.code, "error": message.replace(key, "[redacted]")}


def main():
    cap = {"max_completion_tokens": 64}
    base = {**cap, "reasoning_effort": "none"}
    options = {
        "max_tokens": {"max_tokens": 64, "reasoning_effort": "none"},
        "max_completion_tokens": base,
        "temperature 0": {**base, "temperature": 0},
        "temperature absent": base,
        "effort none": base,
        "effort minimal": {**cap, "reasoning_effort": "minimal"},
        "effort low": {**cap, "reasoning_effort": "low"},
        "effort absent": cap,
        "json_schema": {
            **base,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "check", "strict": True, "schema": SCHEMA},
            },
        },
        "tool": {
            **base,
            "tools": [{"type": "function", "function": {"name": "check", "parameters": SCHEMA}}],
            "tool_choice": "required",
            "parallel_tool_calls": False,
        },
    }
    for model in MODELS:
        for name, params in options.items():
            print(model, name, json.dumps(probe(model, params)), flush=True)


if __name__ == "__main__":
    main()
