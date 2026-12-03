"""Musical analysis: tempo, beat/bar grid, phrase-aligned section changes, cue choice.

Pipeline
--------
1. Decode to mono 22.05 kHz.
2. Beat-track (librosa) and estimate which beat is the downbeat (kick energy).
3. Summarise every bar (timbre, harmony, loudness, low-end) and build a
   bar-by-bar self-similarity matrix; a checkerboard kernel slid along its
   diagonal gives a "novelty" curve whose peaks are section changes.
4. Prefer changes that land on the 8/16-bar phrase grid (how dance music and
   most pop is built), classify each one (drop, break, build, outro...).
5. Optionally add "vocal comes in" cues from the lyric transcription and name
   every cue with the first two words sung after it.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

import numpy as np

from .audio_io import load_audio
from .models import Cue, TrackAnalysis, Word

SR = 22050
HOP = 512


# --------------------------------------------------------------------------- grid
def _beats_and_downbeat(y: np.ndarray):
    import librosa

    onset_env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env, sr=SR, hop_length=HOP, units="frames", tightness=120
    )
    tempo = float(np.atleast_1d(tempo)[0])
    beat_times = librosa.frames_to_time(beat_frames, sr=SR, hop_length=HOP)
    if len(beat_times) < 8:
        raise ValueError("Could not find a steady beat")

    # Most DJ music is fixed-tempo: fit one straight beat grid over the whole
    # track (period + phase that best line up with the onsets). Falls back to
    # the tracker's own beats for live / drifting material.
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    low = S[freqs < 150].sum(axis=0)
    low_on = np.maximum(0, np.diff(low, prepend=low[:1]))
    low_on = low_on / (low_on.max() + 1e-9)
    env = onset_env[: len(low_on)] / (onset_env.max() + 1e-9)
    env = env + 2.0 * low_on[: len(env)]  # kicks matter more than hats
    env_t = librosa.frames_to_time(np.arange(len(env)), sr=SR, hop_length=HOP)
    duration = len(y) / SR

    p0 = 60.0 / tempo
    best = (-1.0, p0, 0.0, 1.0)
    for period in np.linspace(p0 * 0.97, p0 * 1.03, 121):
        k = np.arange(int(duration / period) + 1)
        phases = np.linspace(0, period, 48, endpoint=False)
        grid = phases[:, None] + k[None, :] * period
        sc = np.interp(grid, env_t, env, right=0).sum(axis=1) / len(k)
        j = int(np.argmax(sc))
        if sc[j] > best[0]:
            best = (float(sc[j]), float(period), float(phases[j]), float(sc.mean()))
    peak_score, period, phase0, mean_score = best
    # fine phase search
    k = np.arange(int(duration / period) + 1)
    fine = phase0 + np.linspace(-period / 48, period / 48, 25)
    sc = [np.interp(f + k * period, env_t, env, right=0).sum() for f in fine]
    phase0 = float(fine[int(np.argmax(sc))]) % period
    grid = phase0 + period * np.arange(int((duration - phase0) / period) + 1)
    # A fixed grid that really fits lines up far better than an average phase.
    if peak_score > 2.0 * mean_score:
        beat_times = grid
        tempo = 60.0 / period

    # Downbeat phase (which of every 4 beats is "1"): musical changes - new
    # chords, instruments entering, sections - happen on downbeats, and the
    # kick is usually strongest there.
    frames = np.clip(librosa.time_to_frames(beat_times, sr=SR, hop_length=HOP), 0, S.shape[1] - 1)
    mel = librosa.power_to_db(librosa.feature.melspectrogram(S=S**2, sr=SR, n_mels=40))
    chroma = librosa.feature.chroma_stft(S=S**2, sr=SR)
    feat = np.vstack([mel / 10.0, chroma * 4])
    bounds = np.append(frames, S.shape[1])
    bfeat = np.array([feat[:, a:max(b, a + 1)].mean(1) for a, b in zip(bounds[:-1], bounds[1:])])
    nb = len(bfeat)
    change = np.zeros(nb)
    for i in range(4, nb - 4):  # 4-beats-after vs 4-beats-before
        change[i] = np.linalg.norm(bfeat[i:i + 4].mean(0) - bfeat[i - 4:i].mean(0))
    change = change / (change.max() + 1e-9)
    punch = low_on[frames] / (low_on[frames].max() + 1e-9)
    phase_scores = []
    for p in range(4):
        c = np.sort(change[p::4])[::-1]
        top = c[: max(3, len(c) // 8)].mean() if len(c) else 0  # biggest changes
        phase_scores.append(2.0 * top + punch[p::4].mean())
    phase = int(np.argmax(phase_scores))
    return tempo, beat_times, phase, S


def _bar_features(y, S, bar_starts, duration):
    import librosa

    mel = librosa.feature.melspectrogram(S=S**2, sr=SR)
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(mel), n_mfcc=13)
    chroma = librosa.feature.chroma_stft(S=S**2, sr=SR)
    rms = librosa.feature.rms(S=S)[0]
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    lowband = S[freqs < 150].mean(axis=0)

    edges = list(bar_starts) + [duration]
    frames = librosa.time_to_frames(edges, sr=SR, hop_length=HOP)
    feats, energy, low = [], [], []
    n = mfcc.shape[1]
    for a, b in zip(frames[:-1], frames[1:]):
        a, b = int(np.clip(a, 0, n - 1)), int(np.clip(b, 1, n))
        if b <= a:
            b = min(a + 1, n)
        feats.append(np.concatenate([mfcc[:, a:b].mean(1), chroma[:, a:b].mean(1)]))
        energy.append(20 * np.log10(rms[a:b].mean() + 1e-6))
        low.append(20 * np.log10(lowband[a:b].mean() + 1e-6))
    feats = np.array(feats)
    feats = (feats - feats.mean(0)) / (feats.std(0) + 1e-6)
    feats = np.hstack([feats, (np.array(energy)[:, None] - np.mean(energy)) / (np.std(energy) + 1e-6) * 2])
    return feats, np.array(energy), np.array(low)


def _novelty(feats: np.ndarray, half: int = 4) -> np.ndarray:
    """Foote checkerboard novelty on a bar-level self-similarity matrix."""
    X = feats / (np.linalg.norm(feats, axis=1, keepdims=True) + 1e-9)
    Ssm = X @ X.T
    n = len(Ssm)
    k = np.arange(-half, half)
    g = np.exp(-0.5 * ((k + 0.5) / (half * 0.6)) ** 2)
    sgn = np.sign(k + 0.5)
    kernel = np.outer(g, g) * np.outer(sgn, sgn)  # + within sections, - across
    pad = np.pad(Ssm, half, mode="edge")
    nov = np.zeros(n)
    for i in range(n):
        nov[i] = (pad[i:i + 2 * half, i:i + 2 * half] * kernel).sum()
    nov = np.maximum(nov, 0)
    return nov / (nov.max() + 1e-9)


# ------------------------------------------------------------------------ lyrics
_CLEAN = re.compile(r"[^\w'’-]+", re.UNICODE)


def two_word_hint(words: list[Word], t: float, until: float) -> str:
    picked = []
    for w in words:
        if w.end < t + 0.08 and w.start < t - 0.35:  # sung before the cue
            continue
        if w.start > until:
            break
        token = _CLEAN.sub("", w.text).strip("-'’")
        if token:
            picked.append(token)
        if len(picked) == 2:
            break
    if not picked:
        return ""
    s = " ".join(picked)
    return s[0].upper() + s[1:]


def _vocal_entries(words: list[Word], min_gap: float) -> list[float]:
    """Times where singing starts after at least `min_gap` seconds of no words."""
    out, last_end = [], -1e9
    for w in words:
        if w.start - last_end >= min_gap:
            out.append(w.start)
        last_end = max(last_end, w.end)
    return out


# ---------------------------------------------------------------------- main API
def analyze_track(
    path: str,
    max_cues: int = 8,
    words: Optional[list[Word]] = None,
    y: Optional[np.ndarray] = None,
    log: Callable[[str], None] = lambda s: None,
) -> TrackAnalysis:
    from scipy.signal import find_peaks

    if y is None:
        y = load_audio(path, SR)
    duration = len(y) / SR
    tempo, beats, phase, S = _beats_and_downbeat(y)
    beat_len = 60.0 / tempo
    bar_len = 4 * beat_len
    bar_starts = beats[phase::4]
    # Extend the grid backwards so a bar may start before the first detected beat.
    while bar_starts[0] - bar_len >= -0.05:
        bar_starts = np.insert(bar_starts, 0, bar_starts[0] - bar_len)
    bar_starts = np.maximum(bar_starts, 0.0)
    nbars = len(bar_starts)

    feats, energy, low = _bar_features(y, S, bar_starts, duration)
    nov = _novelty(feats, half=4 if nbars > 24 else 2)

    # First bar where the music is actually playing (skips leading silence).
    loud = np.where(energy > energy.max() - 30)[0]
    first_bar = int(loud[0]) if len(loud) else 0

    # Phrase grid: 8-bar blocks counted from the first musical bar.
    rel = np.arange(nbars) - first_bar
    phrase_bonus = np.where(rel % 16 == 0, 0.35, np.where(rel % 8 == 0, 0.25, np.where(rel % 4 == 0, 0.08, 0)))
    score = nov + phrase_bonus * (nov > 0.08)

    peaks, _ = find_peaks(np.concatenate([[0], score, [0]]), distance=4, height=0.25)
    peaks = [p - 1 for p in peaks if 0 < p - 1 < nbars - 2]

    def mean_e(a, b, arr=energy):
        a, b = max(a, 0), min(b, nbars)
        return float(arr[a:b].mean()) if b > a else float(arr.mean())

    hi = np.percentile(energy[first_bar:], 80) if nbars > first_bar else energy.max()
    lo_thr = np.percentile(energy[first_bar:], 35) if nbars > first_bar else energy.min()
    candidates: list[Cue] = [Cue(float(bar_starts[first_bar]), "start", score=10.0)]
    outro_zone = duration * 0.78
    for p in peaks:
        if p <= first_bar + 1:
            continue
        before, after = mean_e(p - 8, p), mean_e(p, p + 8)
        lb, la = mean_e(p - 8, p, low), mean_e(p, p + 8, low)
        rise = after - before
        t = float(bar_starts[p])
        if t > outro_zone and rise < -1.5:
            kind = "outro"
        elif rise > 2.5 and after >= hi - 2.5 and la - lb > 3:
            kind = "drop"
        elif (rise < -2.5 and after <= lo_thr + 1.5) or (la - lb < -8 and la < np.median(low[first_bar:])):
            kind = "break"
        elif rise > 1.5:
            kind = "build"
        else:
            kind = "phrase"
        weight = {"drop": 1.6, "break": 1.3, "outro": 1.1, "build": 1.0, "phrase": 0.8}[kind]
        candidates.append(Cue(t, kind, score=float(score[p]) * weight))

    if words:
        for t0 in _vocal_entries(words, min_gap=max(4 * bar_len, 6.0)):
            # snap to the bar start at/just before the first word
            i = int(np.searchsorted(bar_starts, t0 + 0.15, side="right") - 1)
            i = max(i, 0)
            t = float(bar_starts[i])
            if t0 - t > bar_len * 0.9:  # pickup word late in the bar: keep beat grid
                j = int(np.searchsorted(beats, t0 + 0.1, side="right") - 1)
                t = float(beats[max(j, 0)])
            same = [c for c in candidates if c.kind != "vocal" and abs(c.time - t) < bar_len * 1.01]
            if same:  # singing starts right on a section change: strengthen it
                for c in same:
                    c.score += 0.5
            else:
                candidates.append(Cue(t, "vocal", score=1.2))

    import os
    if os.environ.get("CUESCRIBE_DEBUG"):
        for c in sorted(candidates, key=lambda c: c.time):
            log(f"    cand {c.time:7.2f} {c.kind:6s} {c.score:.2f}")
    # Choose cues: highest score first, at least 4 bars apart.
    min_gap = 4 * bar_len - 0.05
    chosen: list[Cue] = []
    for c in sorted(candidates, key=lambda c: -c.score):
        clash = [o for o in chosen if abs(o.time - c.time) < min_gap]
        if clash:
            # a vocal entry landing on a structural change: keep the
            # structural kind, it will get the lyric hint anyway
            continue
        chosen.append(c)
        if len(chosen) >= max_cues:
            break
    chosen.sort(key=lambda c: c.time)

    if words:
        for i, c in enumerate(chosen):
            nxt = chosen[i + 1].time if i + 1 < len(chosen) else duration
            c.hint = two_word_hint(words, c.time, min(nxt, c.time + 8 * bar_len))

    log(f"  {tempo:.1f} BPM, {nbars} bars, {len(chosen)} cues")
    return TrackAnalysis(
        path=path, duration=duration, bpm=round(tempo, 2),
        first_downbeat=float(bar_starts[first_bar]), cues=chosen,
        has_lyrics=bool(words),
    )
