"""Verify the byte hashes and recorded counts of locked evaluation fixtures."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


def verify(lock_path):
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    stem = lock_path.name.removesuffix(".lock.json")
    candidates = [lock_path.with_name(stem + ext) for ext in (".yaml", ".yml", ".jsonl", ".json")]
    fixtures = [path for path in candidates if path.is_file()]
    if len(fixtures) != 1:
        raise ValueError(f"Expected one fixture for {stem}, found {len(fixtures)}")
    fixture = fixtures[0]
    data = fixture.read_bytes()
    if sha256(data).hexdigest() != lock["sha256"]:
        raise ValueError(f"{fixture.name} sha256 mismatch")
    if fixture.suffix == ".jsonl":
        rows = [json.loads(line) for line in data.splitlines() if line.strip()]
    elif fixture.suffix == ".json":
        rows = json.loads(data)
    else:
        rows = yaml.safe_load(data)
    if not isinstance(rows, list):
        raise TypeError("Expected a list of cases")
    counts = {"cases": len(rows)}
    if "answerable" in lock or "declines" in lock:
        counts["answerable"] = sum(row["answerable"] is True for row in rows)
        counts["declines"] = sum(row["answerable"] is False for row in rows)
    if "splits" in lock:
        counts["splits"] = dict(Counter(row["split"] for row in rows))
    for key, actual in counts.items():
        if key in lock and lock[key] != actual:
            raise ValueError(f"{key} mismatch: expected {lock[key]}, found {actual}")
    return fixture.name


def main(root=ROOT):
    locks = sorted(root.rglob("*.lock.json"))
    if not locks:
        raise SystemExit(f"No locks found under {root}")
    failed = False
    for path in locks:
        try:
            fixture = verify(path)
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
            print(f"{path.relative_to(root)}: FAIL {error}")
            failed = True
        else:
            print(f"{path.relative_to(root)}: OK {fixture}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
