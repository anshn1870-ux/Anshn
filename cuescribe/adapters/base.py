"""Common interface for DJ-software connectors."""
from __future__ import annotations

import os
import shutil
import time
from typing import Iterable

from ..models import Cue, PlacedCue, TrackAnalysis

MAX_SLOTS = 8


def backup(path: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = f"{path}.cuescribe-backup-{stamp}"
    shutil.copy2(path, dst)
    return dst


def norm_path(p: str) -> str:
    """Normalised key for comparing file paths across apps."""
    p = os.path.normpath(p)
    return os.path.normcase(p)


def place_cues(
    cues: Iterable[Cue],
    existing: dict[int, float],
    mode: str,
    bar_len: float,
    max_slots: int = MAX_SLOTS,
) -> list[PlacedCue]:
    """Map analysed cues onto hot-cue slots.

    existing: occupied slot -> position (seconds) of the user's own cues.
    mode "fill":    keep the user's cues, use only free slots, skip cues that
                    sit within one bar of one the user already set.
    mode "replace": overwrite all hot cues (existing ignored).
    """
    cues = sorted(cues, key=lambda c: c.time)
    if mode == "replace":
        return [PlacedCue(i, c) for i, c in enumerate(cues[:max_slots])]
    free = [s for s in range(max_slots) if s not in existing]
    out = []
    for c in cues:
        if not free:
            break
        if any(abs(c.time - t) < bar_len for t in existing.values()):
            continue
        out.append(PlacedCue(free.pop(0), c))
    return out


class Adapter:
    """A DJ app's library. Subclasses implement discovery and writing."""

    name = "?"
    #: True when the app reads cues straight from the audio file tags
    writes_files = False

    def __init__(self, location: str):
        self.location = location

    def describe(self) -> str:
        return self.location

    def tracks(self) -> list[str]:
        raise NotImplementedError

    def write(self, results: dict[str, TrackAnalysis], mode: str, name_fmt: str,
              log=print) -> str:
        """Write cues for all analysed tracks. Returns a short summary."""
        raise NotImplementedError

    def after_note(self) -> str:
        return ""
