import pytest
from run_retrieval_v2 import Case
from sweep_wix_hybrid import configurations, promote, score, select_hybrid


def test_grid_covers_both_depths_and_complementary_weights():
    grid = configurations()
    assert len(grid) == 12
    for depth in (20, 40):
        for dense in (0.5, 0.6, 0.7, 0.8, 0.9):
            candidate_depth, weights = grid[f"hybrid-{depth}-{dense:.1f}"]
            assert candidate_depth == depth
            assert weights.dense == dense
            assert weights.bm25 == pytest.approx(1 - dense)


def test_score_deduplicates_articles_and_uses_both_cutoffs():
    case = Case("fixture", "fixture question", ("g1", "g2"), True)
    hits = [{"source_path": path} for path in ("g1", "g1", "a", "b", "c", "d", "g2")]
    result = score(case, hits, "dense-20", 10.0)
    assert result["ranked_ids"] == ["g1", "a", "b", "c", "d", "g2"]
    assert result["recall_at_5"] == 0.5
    assert result["recall_at_20"] == 1.0


def test_development_selection_ignores_dense_and_breaks_ties_by_recall_then_depth():
    grid = configurations()
    rows = {
        arm: {
            "recall_at_5": 1.0 if arm.startswith("dense") else 0.5,
            "recall_at_20": 0.7,
        }
        for arm in grid
    }
    rows["hybrid-20-0.8"]["recall_at_20"] = 0.8
    rows["hybrid-40-0.9"]["recall_at_20"] = 0.8
    assert select_hybrid(rows, grid) == "hybrid-20-0.8"


@pytest.mark.parametrize(
    ("r5", "r20", "decision"),
    [
        (0.65, 0.85, False),
        (0.66, 0.79, False),
        (0.66, 0.80, True),
    ],
)
def test_promotion_requires_recall_at_5_gain_without_recall_at_20_drop(
    r5, r20, decision
):
    assert (
        promote(
            {"recall_at_5": 0.65, "recall_at_20": 0.80},
            {"recall_at_5": r5, "recall_at_20": r20},
        )
        is decision
    )
