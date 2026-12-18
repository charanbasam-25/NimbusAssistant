"""Fetch the pinned v2 source files and record their local verification."""
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "Wix/WixQA": (
        "d662dc42479c14e202eccd832f8c4b66a035c4cc", "MIT",
        {
            "wix_kb_corpus/wix_kb_corpus.jsonl": 6221,
            "wixqa_expertwritten/test.jsonl": 200,
            "wixqa_simulated/test.jsonl": 200,
            "wixqa_synthetic/test.jsonl": 6221,
        },
    ),
    "nvidia/TechQA-RAG-Eval": (
        "0b5bbc84b7f07d6d09d063130e90b716d8d4a32a", "Apache-2.0",
        {"train.json": 910, "corpus.zip": None},
    ),
}


def download(url):
    with urlopen(url, timeout=90) as response:
        return response.read()


def write_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def fetch(root=ROOT, *, loader=download, sources=SOURCES):
    datasets = {}
    for dataset, (revision, license_id, files) in sources.items():
        source = f"https://huggingface.co/datasets/{dataset}"
        records = {}
        for filename, expected in files.items():
            content = loader(f"{source}/resolve/{revision}/{filename}")
            path = root / "data/hf" / dataset / revision / filename
            record = {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
            if filename.endswith(".zip"):
                with ZipFile(BytesIO(content)) as archive:
                    damaged = archive.testzip()
                    if damaged:
                        raise ValueError(f"{dataset}: corrupted archive member {damaged}")
                    record["archive_files"] = sum(not entry.is_dir() for entry in archive.infolist())
            else:
                if filename.endswith(".jsonl"):
                    rows = [json.loads(line) for line in content.splitlines()]
                else:
                    rows = json.loads(content)
                if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                    raise ValueError(f"{dataset}/{filename}: expected a list of objects")
                if len(rows) != expected:
                    raise ValueError(f"{dataset}/{filename}: expected {expected} rows, got {len(rows)}")
                record["rows"] = len(rows)
            write_atomic(path, content)
            records[filename] = record

        datasets[dataset] = {
            "source": source,
            "revision": revision,
            "license": license_id,
            "files": records,
        }

    manifest = {"fetched_on": datetime.now(timezone.utc).date().isoformat(), "datasets": datasets}
    write_atomic(root / "docs/corpus-manifest-v2.json", (json.dumps(manifest, indent=2) + "\n").encode())
    return manifest


if __name__ == "__main__":
    print(json.dumps(fetch(), indent=2))
