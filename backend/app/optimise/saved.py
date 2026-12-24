"""Read and write trained policies: one JSON file with the regime model and every agent."""

import json
from pathlib import Path
from typing import Any

import numpy as np

from app.core.models import Frozen
from app.market.regime import RegimeModel
from app.optimise.network import Network
from app.optimise.rahrl import Agent


class PolicyError(RuntimeError):
    """The trained policy file is missing."""


class SavedPolicies(Frozen):
    train_end: str  # the first date training did not see
    seeds: list[int]
    regime: RegimeModel
    agents: list[dict[str, Any]]


def _dump(network: Network) -> dict[str, Any]:
    layers = [[w.tolist(), b.tolist()] for w, b in network.layers]
    return {"hidden": network.hidden, "output": network.output, "layers": layers}


def _load(saved: dict[str, Any]) -> Network:
    layers = [(np.array(w, dtype=float), np.array(b, dtype=float)) for w, b in saved["layers"]]
    return Network(layers, saved["hidden"], saved["output"])


def save_policies(
    path: Path, train_end: str, regime: RegimeModel, agents: dict[int, Agent]
) -> None:
    saved = SavedPolicies(
        train_end=train_end,
        seeds=list(agents),
        regime=regime,
        agents=[{"manager": _dump(a.manager), "worker": _dump(a.worker)} for a in agents.values()],
    )
    path.write_text(json.dumps(saved.model_dump()) + "\n", encoding="utf-8", newline="\n")


def load_policies(path: Path) -> tuple[SavedPolicies, dict[int, Agent]]:
    if not path.is_file():
        raise PolicyError(f"{path.name} is missing: train it with research/train.py")
    saved = SavedPolicies.model_validate_json(path.read_text(encoding="utf-8"))
    agents = {
        seed: Agent(manager=_load(a["manager"]), worker=_load(a["worker"]))
        for seed, a in zip(saved.seeds, saved.agents, strict=True)
    }
    return saved, agents
