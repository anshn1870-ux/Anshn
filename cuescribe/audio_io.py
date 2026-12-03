"""Decode any audio file (mp3, m4a/aac, flac, wav, aiff, ogg, ...) to mono float32.

Uses PyAV (bundled FFmpeg), so no system ffmpeg is required.
"""
from __future__ import annotations

import numpy as np

AUDIO_EXTENSIONS = {
    ".mp3", ".m4a", ".mp4", ".aac", ".flac", ".wav", ".aif", ".aiff",
    ".ogg", ".opus", ".alac", ".wma",
}


def load_audio(path: str, sr: int = 22050) -> np.ndarray:
    import av

    chunks: list[np.ndarray] = []
    with av.open(path) as container:
        stream = next(s for s in container.streams if s.type == "audio")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=sr)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):  # flush
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError(f"No audio decoded from {path}")
    return np.concatenate(chunks).astype(np.float32, copy=False)
