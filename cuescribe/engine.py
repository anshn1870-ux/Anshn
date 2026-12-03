"""Runs a full job: collect tracks from the chosen libraries, analyse, write cues."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from typing import Callable

from .adapters import Adapter
from .adapters.base import norm_path
from .analysis import SR, analyze_track
from .audio_io import load_audio
from .models import TrackAnalysis


@dataclass
class Options:
    max_cues: int = 8
    mode: str = "fill"            # "fill" keeps your own cues, "replace" overwrites
    name_fmt: str = "words"       # "words" | "kind+words" | "kind"
    lyrics: bool = True
    lyrics_model: str = "base"    # tiny | base | small | medium
    language: str | None = None   # None = auto-detect
    dry_run: bool = False


def cache_dir() -> str:
    base = os.environ.get("CUESCRIBE_HOME") or os.path.join(os.path.expanduser("~"), ".cuescribe")
    d = os.path.join(base, "cache")
    os.makedirs(d, exist_ok=True)
    return d


def _cache_key(path: str, opts: Options) -> str:
    st = os.stat(path)
    # Serato writes tags into the file, so key on audio identity, not mtime.
    ident = f"{norm_path(path)}|{st.st_size // 4096}|{opts.max_cues}|{opts.lyrics}|{opts.lyrics_model}|v1"
    return hashlib.sha1(ident.encode()).hexdigest()


@dataclass
class Job:
    adapters: list[Adapter]
    options: Options
    log: Callable[[str], None] = print
    progress: Callable[[int, int, str], None] = lambda i, n, name: None
    on_result: Callable[[TrackAnalysis], None] = lambda a: None
    stop_event: threading.Event = field(default_factory=threading.Event)

    def _refine_hints(self, a: TrackAnalysis, transcriber, y16, language) -> None:
        """Re-listen to a short clip at each cue to get its first two words right."""
        from .analysis import two_word_hint
        bar = 240.0 / a.bpm
        for i, c in enumerate(a.cues):
            nxt = a.cues[i + 1].time if i + 1 < len(a.cues) else a.duration
            until = min(nxt, c.time + 8 * bar)
            if not c.hint and until - c.time < 2:
                continue
            try:
                hint = two_word_hint(transcriber.transcribe_clip(y16, c.time, min(until + 3, c.time + 20), language),
                                     c.time, until)
            except Exception:
                hint = ""
            if hint:
                c.hint = hint

    def load_transcriber(self):
        if not self.options.lyrics:
            return None
        try:
            from .lyrics import LyricsTranscriber
            return LyricsTranscriber(self.options.lyrics_model, log=self.log)
        except Exception as e:
            self.log(f"Lyrics disabled ({e}); cues will be named by section.")
            return None

    def analyse(self, path: str, transcriber=None) -> TrackAnalysis:
        """Analyse one file (or load it from the cache)."""
        opts = self.options
        cpath = os.path.join(cache_dir(), _cache_key(path, opts) + ".json")
        if os.path.exists(cpath):
            with open(cpath, encoding="utf-8") as fh:
                a = TrackAnalysis.from_dict(json.load(fh))
            a.path = path
            return a
        self.log(f"Analysing {os.path.basename(path)}")
        y = load_audio(path, SR)
        words, y16 = None, None
        if transcriber is not None:
            import librosa
            y16 = librosa.resample(y, orig_sr=SR, target_sr=16000)
            words = transcriber.transcribe(y16, opts.language)
        a = analyze_track(path, opts.max_cues, words=words, y=y, log=self.log)
        if transcriber is not None and words:
            self._refine_hints(a, transcriber, y16, opts.language)
        with open(cpath, "w", encoding="utf-8") as fh:
            json.dump(a.to_dict(), fh)
        return a

    def run(self) -> dict[str, TrackAnalysis]:
        opts = self.options
        tracks: dict[str, str] = {}
        for ad in self.adapters:
            try:
                ts = ad.tracks()
            except Exception as e:
                self.log(f"{ad.name}: could not read library ({e})")
                continue
            self.log(f"{ad.name}: {len(ts)} tracks in {ad.describe()}")
            for t in ts:
                tracks.setdefault(norm_path(t), t)

        paths = [p for p in tracks.values() if os.path.isfile(p)]
        missing = len(tracks) - len(paths)
        if missing:
            self.log(f"Skipping {missing} tracks whose files are missing/offline.")

        transcriber = self.load_transcriber() if paths else None

        results: dict[str, TrackAnalysis] = {}
        for i, path in enumerate(paths):
            if self.stop_event.is_set():
                self.log("Stopped.")
                break
            name = os.path.basename(path)
            self.progress(i, len(paths), name)
            try:
                a = self.analyse(path, transcriber)
            except Exception as e:
                self.log(f"  ! {name}: {e}")
                continue
            results[path] = a
            self.on_result(a)
        self.progress(len(paths), len(paths), "")

        if opts.dry_run:
            self.log("Preview only - nothing was written.")
            return results
        for ad in self.adapters:
            if self.stop_event.is_set() and not results:
                break
            try:
                self.log(ad.write(results, opts.mode, opts.name_fmt, log=self.log))
                note = ad.after_note()
                if note:
                    self.log("  -> " + note)
            except PermissionError:
                self.log(f"{ad.name}: library file is locked - close {ad.name} and run again.")
            except Exception as e:
                self.log(f"{ad.name}: failed to write cues ({e})")
        return results
