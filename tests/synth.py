"""Generate a synthetic dance track with known structure for tests."""
import numpy as np
import soundfile as sf

SR = 22050


def make_track(path, bpm=128.0, lead_in=0.5, seed=0):
    """Structure (bars): intro 16 (kick+hats) | break 8 (pad) | drop 16 (all) | outro 8 (kick).

    Returns list of (section_name, start_seconds).
    """
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = 4 * beat
    layout = [("intro", 16, "kh"), ("break", 8, "p"), ("drop", 16, "khbp"), ("outro", 8, "k")]
    total = lead_in + sum(n for _, n, _ in layout) * bar + 1.0
    y = np.zeros(int(total * SR), dtype=np.float32)

    def add(t, sig):
        i = int(t * SR)
        j = min(len(y), i + len(sig))
        y[i:j] += sig[: j - i]

    tt = np.arange(int(0.25 * SR)) / SR
    kick = (np.sin(2 * np.pi * (50 + 120 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)).astype(np.float32)
    hat = (rng.standard_normal(int(0.05 * SR)) * np.exp(-np.arange(int(0.05 * SR)) / SR * 80) * 0.25).astype(np.float32)
    starts = []
    t = lead_in
    for name, nbars, parts in layout:
        starts.append((name, t))
        for b in range(nbars * 4):
            bt = t + b * beat
            if "k" in parts:
                add(bt, kick * (1.0 if b % 4 == 0 else 0.85))
            if "h" in parts:
                add(bt + beat / 2, hat)
            if "b" in parts:
                ts = np.arange(int(beat * SR)) / SR
                add(bt, (0.35 * np.sign(np.sin(2 * np.pi * 55 * ts)) * np.exp(-ts * 3)).astype(np.float32))
        if "p" in parts:
            ts = np.arange(int(nbars * bar * SR)) / SR
            pad = sum(np.sin(2 * np.pi * f * ts) for f in (220, 277.2, 329.6)) * 0.12
            add(t, (pad * np.minimum(1, ts / 0.5)).astype(np.float32))
        t += nbars * bar
    y /= np.abs(y).max() * 1.1
    sf.write(path, y, SR)
    return starts, bar
