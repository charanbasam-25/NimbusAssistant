import json

import check_headline
import pytest


@pytest.mark.parametrize(
    ("section", "metric", "change"),
    [
        ("expert", "p95_seconds", 0.01),
        ("holdout_v2", "decline_cases", 1),
        ("tickets", "unapproved_writes", 1),
        ("multi_turn", "writes", 1),
        ("router_dev", "labelled_turns", 1),
        ("claim_audit", "unsupported_answers", 1),
        ("retrieval_dev", "recall_at_5_percent", 0.01),
        ("retrieval_verify", "recall_at_5_percent", 0.01),
    ],
)
def test_changed_headline_fails(tmp_path, section, metric, change):
    reports = check_headline.REPORTS
    headline = json.loads((reports / "headline.json").read_text())
    for name, entry in headline.items():
        if name == "models":
            continue
        source = reports / entry["rows"]
        target = tmp_path / entry["rows"]
        target.parent.mkdir(exist_ok=True)
        target.symlink_to(source)
    headline[section][metric] += change
    path = tmp_path / "headline.json"
    path.write_text(json.dumps(headline))
    with pytest.raises(ValueError, match=section):
        check_headline.check(path)
