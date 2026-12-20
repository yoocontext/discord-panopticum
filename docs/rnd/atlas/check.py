"""Check the frozen synthetic run without a model or Discord connection."""

import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from report import render


def check(
    *,
    folder: Path,
    repeat: Path | None,
) -> None:
    raw = (folder / "snapshot.json").read_bytes()
    data = json.loads(raw)
    fixture = Path(__file__).with_name("fiction.txt").read_bytes()
    assert data["corpus"] == hashlib.sha256(fixture).hexdigest()
    assert len(data["runs"]) == 32

    with TemporaryDirectory() as work:
        target = Path(work)
        (target / "snapshot.json").write_bytes(raw)
        render(folder=target)

        assert (target / "results.json").read_bytes() == (
            folder / "results.json"
        ).read_bytes()

        assert "__SNAPSHOT__" not in (target / "index.html").read_text()

    if repeat:
        other = json.loads((repeat / "snapshot.json").read_bytes())
        del data["time"], other["time"]
        assert data == other


if __name__ == "__main__":
    check(
        folder=Path(__file__).parent / "snapshots/20261220T125155Z",
        repeat=Path(sys.argv[1]) if len(sys.argv) > 1 else None,
    )
