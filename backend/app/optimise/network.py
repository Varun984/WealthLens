"""Run a small trained network with numpy, so the app needs no deep learning library."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.optimise.construction import Array


@dataclass(frozen=True)
class Network:
    layers: Sequence[tuple[Array, Array]]  # (weights, bias) from input to output
    hidden: Literal["tanh", "relu"]
    output: Literal["clip", "tanh"]  # how the action is kept inside [-1, 1]

    def __call__(self, x: Array) -> Array:
        for weights, bias in self.layers[:-1]:
            x = weights @ x + bias
            x = np.tanh(x) if self.hidden == "tanh" else np.maximum(x, 0)
        weights, bias = self.layers[-1]
        x = weights @ x + bias
        action: Array = np.tanh(x) if self.output == "tanh" else np.clip(x, -1, 1)
        return action
