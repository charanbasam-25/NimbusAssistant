# M2.2 tool-calling adapter — 2026-12-21

`ChatLLM.chat()` still returns plain text for the direct answer path.
`chat_with_tools()` sends function definitions through the OpenAI-compatible
Chat Completions endpoint and returns typed calls with parsed JSON-object
arguments. This covers the documented [OpenAI tool-call shape](https://platform.openai.com/docs/guides/function-calling)
and [Ollama-compatible endpoint](https://docs.ollama.com/api/openai-chat-completions).
No tool is executed by the adapter. A later agent node must validate each
tool's arguments and derive authorization from server state.

Offline HTTP fixtures cover string arguments, object arguments, missing IDs,
usage, tool results, text replies, malformed JSON, non-object arguments,
duplicate IDs, and truncated responses. Invalid tool completions fail closed.
A scripted fake and [two-turn synthetic cassette](../../apps/api/tests/cassettes/tool-roundtrip.jsonl)
replay a search request and final response. The cassette stores request hashes,
not prompt text. [Per-case assertions](../../apps/api/tests/test_tool_llm.py)
are the evidence for these checks.

- Focused: `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q apps/api/tests/test_tool_llm.py apps/api/tests/test_auth_api.py apps/api/tests/test_agent_graph.py -m 'not integration'` — 61 passed.
- Full non-integration: `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q apps/api/tests evals -m 'not integration'` — 393 passed, 27 deselected.
- Ruff check and format check on the changed Python files passed.

No hosted API call was made. Live model tool-selection quality remains for the
router and agent evaluations; `MODE=agentic` still fails closed.
