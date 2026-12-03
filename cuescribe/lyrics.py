"""Lyric transcription with word-level timestamps (faster-whisper, runs offline).

The model (~75 MB for "base", ~480 MB for "small") is downloaded once on first
use and cached in the user's profile; after that no internet is needed.
"""
from __future__ import annotations

import os
import re
from typing import Callable, Optional

import numpy as np

from .models import Word

# Whisper likes to invent these on instrumentals.
_HALLUCINATIONS = re.compile(
    r"^(thank you|thanks for watching|subscribe|you|music|\[music\]|♪+|bye|okay)[.!]*$", re.I
)


def model_dir() -> str:
    base = os.environ.get("CUESCRIBE_HOME") or os.path.join(os.path.expanduser("~"), ".cuescribe")
    path = os.path.join(base, "models")
    os.makedirs(path, exist_ok=True)
    return path


class LyricsTranscriber:
    def __init__(self, model_size: str = "base", log: Callable[[str], None] = lambda s: None):
        from faster_whisper import WhisperModel

        log(f"Loading lyrics model '{model_size}' (first run downloads it)...")
        self.model = WhisperModel(model_size, device="auto", compute_type="int8",
                                  download_root=model_dir())

    def transcribe_clip(self, audio_16k: np.ndarray, start: float, end: float,
                        language: Optional[str] = None) -> list[Word]:
        """Transcribe only [start-0.5, end] - far more reliable for the first
        words right after a cue than a whole-song pass."""
        a = max(0, int((start - 0.5) * 16000))
        b = min(len(audio_16k), int(end * 16000))
        if b - a < 16000:
            return []
        words = self.transcribe(audio_16k[a:b], language, min_prob=0.45)
        off = a / 16000
        return [Word(w.start + off, w.end + off, w.text) for w in words]

    def transcribe(self, audio_16k: np.ndarray, language: Optional[str] = None,
                   min_prob: float = 0.3) -> list[Word]:
        segments, _info = self.model.transcribe(
            audio_16k,
            language=language,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 700},
            condition_on_previous_text=False,
            no_speech_threshold=0.5,
            beam_size=3,
        )
        words: list[Word] = []
        for seg in segments:
            if seg.no_speech_prob > 0.7 or _HALLUCINATIONS.match(seg.text.strip()):
                continue
            for w in seg.words or []:
                if w.probability < min_prob or not w.word.strip():
                    continue
                words.append(Word(float(w.start), float(w.end), w.word.strip()))
        return words
