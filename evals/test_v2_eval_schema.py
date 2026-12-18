import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

SCHEMA = Path(__file__).parent / "schemas/v2-eval-row.schema.json"
SETS = [
    ("Wix/WixQA", "expertwritten", "wix", "expert"),
    ("Wix/WixQA", "simulated", "wix", "upstream-unreviewed"),
    ("Wix/WixQA", "synthetic", "wix", "LLM-labelled"),
    ("nvidia/TechQA-RAG-Eval", "held-out", "techqa", "upstream-unreviewed"),
    ("Nimbus Cloud", "access-audit", "nimbus-cloud", "reviewed-synthetic"),
]


@pytest.fixture
def validator():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def make_row(dataset, cohort, tenant, tier, index):
    row_id = f"fixture-{index}"
    answerable = not (
        index == 2 and dataset in {"nvidia/TechQA-RAG-Eval", "Nimbus Cloud"}
    )
    provenance = {
        "dataset": dataset,
        "cohort": cohort,
        "revision": "a" * 40,
        "source_row_id": row_id,
        "label_tier": tier,
    }
    if tier == "reviewed-synthetic":
        provenance["reviewer"] = "fixture-reviewer"
    return {
        "id": row_id,
        "tenant_id": tenant,
        "question": "Where is the example setting?",
        "answerable": answerable,
        "reference_answer": "Use the example menu." if answerable else None,
        "evidence_ids": [f"example-{index}"] if answerable else [],
        "provenance": provenance,
    }


@pytest.mark.parametrize("dataset, cohort, tenant, tier", SETS)
@pytest.mark.parametrize("index", range(3))
def test_provenance_fixtures(validator, dataset, cohort, tenant, tier, index):
    validator.validate(make_row(dataset, cohort, tenant, tier, index))


@pytest.mark.parametrize(
    "field, value", [("evidence_ids", []), ("reference_answer", None), ("answerable", False)]
)
def test_rejects_inconsistent_answer_fields(validator, field, value):
    row = make_row(*SETS[0], 0)
    row[field] = value
    with pytest.raises(ValidationError):
        validator.validate(row)


@pytest.mark.parametrize(
    "field, value", [("reviewer", ""), ("revision", "main"), ("label_tier", "confirmed")]
)
def test_rejects_invalid_provenance(validator, field, value):
    row = make_row(*SETS[-1], 0)
    row["provenance"][field] = value
    with pytest.raises(ValidationError):
        validator.validate(row)


def test_requires_provenance(validator):
    row = make_row(*SETS[0], 0)
    del row["provenance"]
    with pytest.raises(ValidationError):
        validator.validate(row)
