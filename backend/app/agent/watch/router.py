from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.agent.watch.models import WatchYear
from app.config import Settings, get_settings
from app.core.models import Source, ToolResult

router = APIRouter(tags=["watch"])


@router.get("/watch")
def read(settings: Annotated[Settings, Depends(get_settings)]) -> ToolResult[WatchYear]:
    """The recorded year of the watcher. scripts/record_watch.py writes it."""
    path = settings.watch_dir / "year.json"
    if not path.is_file():
        raise HTTPException(404, "No year has been recorded yet")
    year = WatchYear.model_validate_json(path.read_bytes())
    return ToolResult[WatchYear](
        tool="agent.watch",
        data=year,
        sources=[Source(id="watch", ref=f"data/watch/{path.name}", as_of=year.recorded_on)],
        warnings=[
            f"A recording made on {year.recorded_on} with the live model, on the demo family.",
            "Every proposal that passed its checks is treated as approved, to show what follows.",
            "Prices, rules and purchases after each simulated day are hidden from the agent, but"
            " the language model was trained later and may know what markets did.",
            "One year and one family. A different year could look worse.",
        ],
    )
