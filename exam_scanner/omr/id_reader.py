"""O'quvchi ID va Test ID bubble-gridlarini o'qish (har ustunda aniq bitta raqam)."""
from __future__ import annotations

from dataclasses import dataclass

from omr.bubble_detection import BubbleReader
from omr.config import OmrConfig


@dataclass
class IdRead:
    text: str            # noaniq ustun '?' bilan
    complete: bool       # barcha ustunlar aniq o'qildimi
    confidence: float    # eng zaif ustun ishonchi (0..1)
    fills: list[list[float]]


def read_grid(reader: BubbleReader, grid: list[list[tuple[float, float]]], cfg: OmrConfig) -> IdRead:
    digits, confs, all_fills, complete = [], [], [], True
    for col in grid:
        fills = reader.fills_for_group(col)
        all_fills.append([round(f, 3) for f in fills])
        hi = [i for i, v in enumerate(fills) if v >= cfg.t_mark]
        unclear = [i for i, v in enumerate(fills) if cfg.t_blank < v < cfg.t_mark]
        if len(hi) == 1 and not unclear:
            others = max(v for j, v in enumerate(fills) if j != hi[0])
            digits.append(str(hi[0]))
            confs.append(max(0.0, min(1.0, fills[hi[0]] - others)))
        else:
            digits.append("?")
            confs.append(0.0)
            complete = False
    return IdRead("".join(digits), complete, round(min(confs) if confs else 0.0, 3), all_fills)
