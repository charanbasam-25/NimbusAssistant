import json
from hashlib import sha256

import check_locks
import pytest


@pytest.mark.parametrize("change", ["tamper", "missing", "cases", "answerable"])
def test_invalid_lock_fails(tmp_path, change, capsys):
    folder = tmp_path / "nested"
    folder.mkdir()
    fixture = folder / "sample.jsonl"
    data = b'{"answerable":true}\n{"answerable":false}\n'
    fixture.write_bytes(data)
    lock = {"sha256": sha256(data).hexdigest(), "cases": 2, "answerable": 1}
    path = folder / "sample.lock.json"
    path.write_text(json.dumps(lock))
    assert check_locks.main(tmp_path) == 0
    capsys.readouterr()

    if change == "tamper":
        fixture.write_bytes(data + b"\n")
    elif change == "missing":
        fixture.unlink()
    else:
        lock[change] += 1
        path.write_text(json.dumps(lock))

    assert check_locks.main(tmp_path) == 1
    output = capsys.readouterr().out.splitlines()
    assert len(output) == 1
    assert "nested/sample.lock.json: FAIL" in output[0]
