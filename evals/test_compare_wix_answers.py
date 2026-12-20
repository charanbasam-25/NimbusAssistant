import pytest
from compare_wix_answers import ARMS, cost, fingerprint, public_trial, summarize


def test_arms_isolate_budget_then_selector():
    assert ARMS["240-current"][1] == ARMS["512-current"][1]
    assert ARMS["512-current"][0] == ARMS["512-distinct"][0]
    assert ARMS["512-current"][1] != ARMS["512-distinct"][1]


def test_fingerprint_includes_evidence_order_and_text():
    one = {"number": 1, "text": "text one", "source_path": "1"}
    two = {"number": 2, "text": "text two", "source_path": "2"}
    assert fingerprint([one, two]) != fingerprint([two, one])
    assert fingerprint([one, two]) != fingerprint([one, {**two, "text": "changed"}])


def test_cost_uses_cached_and_uncached_rates():
    assert cost(
        {"prompt_tokens": 100, "cached_prompt_tokens": 30, "completion_tokens": 20}
    ) == (pytest.approx((70 * 0.40 + 30 * 0.10 + 20 * 1.60) / 1_000_000))


def test_public_row_filters_text_and_keeps_cost():
    trial = {
        "question_id": "private-key",
        "case_id": "expert:1",
        "query": "private",
        "reference": "private",
        "answer": "private",
        "evidence": "private",
        "usage": {"completion_tokens": 10},
    }
    result = public_trial(trial, {"question_id": "private-key", "quality": "fail"})
    assert set(result) == {"case_id", "usage", "quality", "estimated_usd"}
    assert result["estimated_usd"] == pytest.approx(0.000016)


def test_summary_keeps_withheld_and_invalid_out_of_quality_denominator():
    base = {
        "gold_ids": ["gold"],
        "cited_ids": ["gold"],
        "status": "answered",
        "detail": "valid_numbers",
        "latency_ms": 100,
        "estimated_usd": 0.001,
        "input_passages": 5,
    }
    rows = [
        {**base, "quality": "pass", "faithful": True, "complete": True},
        {**base, "quality": "invalid"},
        {
            **base,
            "quality": "not_released",
            "status": "withheld",
            "detail": "incomplete",
        },
    ]
    report = summarize(rows)
    assert (report["questions"], report["released"], report["quality_scored"]) == (
        3,
        2,
        1,
    )
    assert (report["quality_pass"], report["judge_invalid"], report["incomplete"]) == (
        1,
        1,
        1,
    )


def test_ranking_challenger_reorders_primary_articles_without_dropping_passages():
    from compare_wix_answers import reorder_article_heads

    hits = [
        {"source_path": source, "chunk_id": chunk}
        for source, chunk in (
            ("first", "a"),
            ("first", "b"),
            ("second", "c"),
            ("third", "d"),
        )
    ]
    ordered = reorder_article_heads(hits, ["third", "first", "second"], 2)
    assert [hit["chunk_id"] for hit in ordered] == ["d", "a", "b", "c"]
