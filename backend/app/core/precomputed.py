"""Read a slow result from a file made when the deployment image was built.

Only for that image, where code and data can't change afterwards. Anywhere else the folder is not
set and every result is computed, so a code change can never show an old number.
"""

from collections.abc import Callable
from pathlib import Path

from app.core.models import Frozen


def precomputed[T: Frozen](
    folder: Path | None, name: str, kind: type[T], compute: Callable[[], T]
) -> T:
    if folder is None:
        return compute()
    path = folder / f"{name}.json"
    if path.is_file():
        return kind.model_validate_json(path.read_text(encoding="utf-8"))
    result = compute()
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(), encoding="utf-8", newline="\n")
    return result
