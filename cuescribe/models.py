"""Shared data types."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

# Colour per cue kind (RGB). Chosen to read well in every DJ app's palette.
KIND_COLORS = {
    "start": (0x28, 0xE2, 0x14),   # green
    "vocal": (0x00, 0x9C, 0xFF),   # blue
    "build": (0xFF, 0xA0, 0x00),   # orange
    "drop": (0xE6, 0x00, 0x2D),    # red
    "break": (0xA0, 0x40, 0xFF),   # purple
    "phrase": (0x00, 0xC8, 0xC8),  # cyan
    "outro": (0xFF, 0xD0, 0x00),   # yellow
}

KIND_LABELS = {
    "start": "Start",
    "vocal": "Vocal",
    "build": "Build",
    "drop": "Drop",
    "break": "Break",
    "phrase": "Phrase",
    "outro": "Outro",
}


@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Cue:
    time: float            # seconds from the start of the file
    kind: str              # one of KIND_COLORS
    hint: str = ""         # first two sung words after the cue (may be empty)
    score: float = 0.0     # how strongly the analysis believes in this cue

    @property
    def color(self) -> tuple[int, int, int]:
        return KIND_COLORS.get(self.kind, KIND_COLORS["phrase"])

    def name(self, fmt: str = "words") -> str:
        """Name shown in the DJ software.

        fmt="words"      -> "hello there"  (falls back to "Drop" when no vocals)
        fmt="kind+words" -> "Drop · hello there"
        fmt="kind"       -> "Drop"
        """
        label = KIND_LABELS.get(self.kind, self.kind.title())
        if fmt == "kind" or not self.hint:
            return label
        if fmt == "kind+words":
            return f"{label} · {self.hint}"
        return self.hint


@dataclass
class TrackAnalysis:
    path: str
    duration: float
    bpm: float
    first_downbeat: float
    cues: list[Cue] = field(default_factory=list)
    has_lyrics: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TrackAnalysis":
        cues = [Cue(**c) for c in d.get("cues", [])]
        return cls(
            path=d["path"], duration=d["duration"], bpm=d["bpm"],
            first_downbeat=d["first_downbeat"], cues=cues,
            has_lyrics=d.get("has_lyrics", False),
        )


@dataclass
class PlacedCue:
    """A cue assigned to a concrete hot-cue slot (0-based)."""
    slot: int
    cue: Cue
