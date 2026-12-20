"""Keep the structured retry compatible with the frozen claim parser."""

import json

import retry_wix_expert_judge as runner


def test_retry_uses_claim_audit_schema(monkeypatch):
    class Stub:
        def __init__(self, model, url, key, *, timeout, max_tokens, response_format):
            schema = response_format["json_schema"]["schema"]
            assert schema["required"] == ["claims"]
            assert {"claim", "reason", "status"} == set(
                schema["properties"]["claims"]["items"]["required"]
            )
            self.usage = {"completion_tokens": 10}

        def chat(self, messages):
            assert '"claims"' in messages[0]["content"]
            return json.dumps(
                {
                    "claims": [
                        {
                            "claim": "The site is published",
                            "status": "unsupported",
                            "reason": "No status",
                        }
                    ]
                }
            )

    monkeypatch.setattr(runner, "ChatLLM", Stub)
    row = {
        "question_id": "expert:1",
        "query": "Is my site published?",
        "answer": "The site is published [1].",
        "passages": [{"number": 1, "text": "Publish via the editor."}],
    }
    verdict = runner.retry(row, model="local", url="http://localhost")
    assert verdict["judge_label"] == "fail"
    assert verdict["judge_usage"] == {"completion_tokens": 10}
