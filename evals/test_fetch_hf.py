import hashlib
import json
from datetime import date

import pytest

from scripts.fetch_hf import fetch


def test_fetch_records_pinned_download(tmp_path):
    dataset = "test/corpus"
    revision = "a" * 40
    content = b'{"id": 1}\n{"id": 2}\n'
    sources = {dataset: (revision, "MIT", {"kb/train.jsonl": 2})}

    def loader(url):
        assert url == f"https://huggingface.co/datasets/{dataset}/resolve/{revision}/kb/train.jsonl"
        return content

    result = fetch(tmp_path, loader=loader, sources=sources)
    assert (tmp_path / f"data/hf/{dataset}/{revision}/kb/train.jsonl").read_bytes() == content
    assert json.loads((tmp_path / "docs/corpus-manifest-v2.json").read_bytes()) == result
    date.fromisoformat(result["fetched_on"])
    entry = result["datasets"][dataset]
    assert (entry["license"], entry["revision"]) == ("MIT", revision)
    assert entry["files"]["kb/train.jsonl"] == {
        "rows": 2,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def test_fetch_rejects_incomplete_rows(tmp_path):
    with pytest.raises(ValueError, match="expected 2 rows, got 1"):
        fetch(
            tmp_path,
            loader=lambda _url: b'{"id": 1}\n',
            sources={"test/corpus": ("a" * 40, "MIT", {"train.jsonl": 2})},
        )
    assert not (tmp_path / "docs/corpus-manifest-v2.json").exists()
