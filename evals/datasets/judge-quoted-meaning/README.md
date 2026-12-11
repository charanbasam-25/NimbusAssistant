# Quoted-meaning judge review

The [development set](development/assistant-labels.jsonl) has 10 new synthetic
cases in five pairs. Each pair uses the same source to test a supported reading
and a different meaning the source does not support. The development labels
are assistant-reviewed. The eight previously reviewed unedited answers are
known cases for regression testing.

The [owner packet](heldout/OWNER_REVIEW.md) has 12 separate synthetic cases
with new questions and citations. The [owner labels](heldout/owner-labels.jsonl)
record six passes and six failures, supplied by packet number without notes.
Each label binds to the question, answer, and sources with an evidence digest.
Hosted v4 and v6 each matched all 12 owner labels.
[Hosted comparison](../../reports/judge-quoted-meaning-holdout-2026-12-11.md)

Mark **pass** if the cited text supports every material claim, including the
role or meaning the answer assigns to the phrase. Mark **fail** if a source
contains the quoted words but assigns them a different role, or provides no
evidence for the role the answer claims. A supported paraphrase is acceptable.
Provide verdicts by packet number, with optional notes.

Keep future results separate from the original v4 calibration. This is a
targeted evaluation of citation meaning and cannot estimate serving quality.
