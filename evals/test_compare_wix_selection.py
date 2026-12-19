import pytest
from compare_wix_selection import (
    BASE,
    choose_passages,
    measure_case,
    recommend_depth,
    summarize,
)
from run_retrieval_v2 import Case


def passage(page, suffix):
    return {
        "chunk_id": f"{page}:{suffix}",
        "source_path": page,
        "heading": suffix,
        "content": f"Body for {page}",
    }


def test_distinct_policy_uses_the_sibling_budget_for_more_articles():
    hits = [passage("one", "title"), passage("one", "example")]
    hits += [passage(str(page), "title") for page in range(2, 8)]
    baseline = choose_passages(hits, BASE)
    assert len(baseline) == 6
    assert len({hit["source_path"] for hit in baseline}) == 5
    assert len({hit["source_path"] for hit in choose_passages(hits, "6+1")}) == 6
    assert [hit["source_path"] for hit in choose_passages(hits, "7-distinct")] == [
        "one",
        "2",
        "3",
        "4",
        "5",
        "6",
        "7",
    ]


def test_context_recall_separate_from_retrieval_recall_and_any_gold():
    hits = [passage(str(page), "title") for page in range(1, 9)]
    case = Case("expert:1", "fixture", ("1", "7", "outside"), True)
    row = measure_case(case, hits, "7-distinct", 20, 10.0, 2.0)
    assert row["recall_at_5"] == pytest.approx(1 / 3)
    assert row["context_recall"] == pytest.approx(2 / 3)
    assert row["candidate_any_gold"]
    assert summarize([row])["p95_ms"] >= 12.0


@pytest.mark.parametrize(
    ("recall", "p95", "depth"),
    [
        (0.70, 115, 40),
        (0.66, 110, 20),
        (0.70, 125, 20),
    ],
)
def test_depth_promotion_requires_both_recall_and_latency_gates(recall, p95, depth):
    assert (
        recommend_depth(
            {
                "20:7-distinct": {"context_recall": 0.65, "p95_ms": 100},
                "40:7-distinct": {"context_recall": recall, "p95_ms": p95},
            },
            "7-distinct",
        )
        == depth
    )
