# Fresh Wix human review

The project owner instructed us to apply each existing case-level label to
both blinded answers. The score uses that shared-label procedure, so it does
not provide independent judgments for A and B. The answers were generated
before labeling with the same pinned answer model, 768-token cap, and citation
release checks. [Blinded packet](../../docs/WIX_FRESH_HUMAN_REVIEW.md)

| Retrieval configuration | Pass | Fail | Pass rate |
| --- | ---: | ---: | ---: |
| Current chunk-level hybrid | 14 | 0 | 100% |
| Article-level score fusion | 14 | 0 | 100% |

All 14 included pairs tie. This review provides no basis to promote score
fusion over current hybrid. The labels score answer pass rate only.

The owner excluded WXR-08 for overlap with a synthetic question and WXR-12's
source article, and WXR-10 for ambiguous rubric wording about matching rules.
[Per-answer labels and revealed ranker mapping](wix-fresh-human-review-labels.csv)
