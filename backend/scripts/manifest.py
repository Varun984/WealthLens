"""Record where each cached dataset came from, with a hash the cache reader checks."""

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path


def record(cache: Path, dataset: str, filename: str, as_of: date, source: str) -> None:
    path = cache / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    manifest[dataset] = {
        "file": filename,
        "as_of": as_of.isoformat(),
        "source": source,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256((cache / filename).read_bytes()).hexdigest(),
    }
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
