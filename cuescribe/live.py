"""Live Connect: run next to the DJ software and cue new tracks automatically.

Serato, rekordbox and Traktor offer no plugin interface for third-party
software, so CueScribe connects from the outside:

* It sees which DJ app is running (by its process).
* It watches that app's library. When tracks are added, they are analysed in
  the background straight away.
* It writes the cues at the safest moment for each app:
    - Serato: immediately. Serato reads cues from the file when a track loads.
    - rekordbox: the XML bridge file is updated immediately. Refresh the
      "rekordbox xml" tree and import the new tracks.
    - Traktor / VirtualDJ: they rewrite their library file when they quit and
      would erase anything written while they run, so cues are queued and
      written a few seconds after the app closes. They show next time you open it.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Callable

from .adapters import open_adapter
from .adapters.base import norm_path
from .engine import Job, Options, cache_dir
from .models import TrackAnalysis

APP_NAMES = {
    "serato": "Serato DJ",
    "rekordbox": "rekordbox",
    "traktor": "Traktor",
    "virtualdj": "VirtualDJ",
}
# Process name prefixes (lower case, without .exe) on Windows and macOS.
PROCESS_PREFIXES = {
    "serato": ("serato dj",),
    "rekordbox": ("rekordbox",),
    "traktor": ("traktor",),
    "virtualdj": ("virtualdj", "virtual dj"),
}
WRITE_WHILE_RUNNING = {"serato", "rekordbox"}
SETTLE_SECONDS = 6  # let the DJ app finish saving its library after it quits


def running_apps() -> set[str]:
    """Keys of the DJ apps that are running right now."""
    import psutil

    found = set()
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name.endswith(".exe"):
            name = name[:-4]
        if "agent" in name or "helper" in name or "updater" in name:
            continue
        for key, prefixes in PROCESS_PREFIXES.items():
            if name.startswith(prefixes):
                found.add(key)
    return found


def _state_path() -> str:
    return os.path.join(os.path.dirname(cache_dir()), "live_state.json")


class LiveConnector(threading.Thread):
    def __init__(
        self,
        libraries: list[tuple[str, str]],
        options: Options,
        log: Callable[[str], None] = print,
        on_status: Callable[[dict[str, str]], None] = lambda s: None,
        on_result: Callable[[TrackAnalysis], None] = lambda a: None,
        interval: float = 15.0,
        process_lister: Callable[[], set[str]] = running_apps,
    ):
        super().__init__(daemon=True)
        self.libraries = libraries
        self.options = options
        self.log = log
        self.on_status = on_status
        self.on_result = on_result
        self.interval = interval
        self.running_apps = process_lister
        self.stop_event = threading.Event()
        self.job = Job([], options, log=log, stop_event=self.stop_event)
        self.transcriber = None
        self._transcriber_loaded = False
        # per library: written paths (persisted), queued results, failures
        self.done: dict[str, set[str]] = {}
        self.pending: dict[str, dict[str, TrackAnalysis]] = {loc: {} for _, loc in libraries}
        self.failed: set[str] = set()
        self.was_running: set[str] = set()
        self._load_state()

    # ------------------------------------------------------------- persistence
    def _load_state(self):
        try:
            with open(_state_path(), encoding="utf-8") as fh:
                raw = json.load(fh)
            self.done = {k: set(v) for k, v in raw.items()}
        except Exception:
            self.done = {}
        for _, loc in self.libraries:
            self.done.setdefault(loc, set())

    def _save_state(self):
        try:
            with open(_state_path(), "w", encoding="utf-8") as fh:
                json.dump({k: sorted(v) for k, v in self.done.items()}, fh)
        except Exception as e:
            self.log(f"Live Connect: could not save state ({e})")

    # ------------------------------------------------------------------- loop
    def stop(self):
        self.stop_event.set()

    def run(self):
        self.log("Live Connect started. Leave CueScribe open while you DJ.")
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception as e:  # never let the watcher die
                self.log(f"Live Connect: {e}")
            self.stop_event.wait(self.interval)
        self.log("Live Connect stopped.")

    def tick(self):
        running = self.running_apps()
        # Apps that just quit: flush their queue once they've finished saving.
        just_closed = self.was_running - running
        if just_closed:
            self.stop_event.wait(SETTLE_SECONDS)
        self.was_running = running

        for key, loc in self.libraries:
            if self.stop_event.is_set():
                return
            self._analyse_new(key, loc, running)
            self._flush(key, loc, running)
        self._report(running)

    def _analyse_new(self, key: str, loc: str, running: set[str]):
        try:
            tracks = open_adapter(key, loc).tracks()
        except Exception as e:
            self.log(f"{APP_NAMES[key]}: cannot read library yet ({e})")
            return
        done, queued = self.done[loc], self.pending[loc]
        new = [t for t in tracks
               if norm_path(t) not in done and t not in queued
               and norm_path(t) not in self.failed and os.path.isfile(t)]
        for path in new:
            if self.stop_event.is_set():
                return
            if not self._transcriber_loaded:
                self.transcriber = self.job.load_transcriber()
                self._transcriber_loaded = True
            try:
                a = self.job.analyse(path, self.transcriber)
            except Exception as e:
                self.log(f"  ! {os.path.basename(path)}: {e}")
                self.failed.add(norm_path(path))
                continue
            queued[path] = a
            self.on_result(a)
            # Serato / rekordbox: write as we go so the cues are there fast
            if key in WRITE_WHILE_RUNNING and len(queued) >= (1 if key == "serato" else 25):
                self._flush(key, loc, running)
            self._report(running)

    def _flush(self, key: str, loc: str, running: set[str]):
        queued = self.pending[loc]
        if not queued:
            return
        if key not in WRITE_WHILE_RUNNING and key in running:
            return  # wait until the app quits
        try:
            adapter = open_adapter(key, loc)  # re-read: the app may have changed it
            batch = dict(queued)
            if key == "rekordbox":
                # The XML is rebuilt from your export each time: include every
                # track cued so far (their analysis comes from the cache).
                for t in adapter.tracks():
                    if norm_path(t) in self.done[loc] and t not in batch and os.path.isfile(t):
                        try:
                            batch[t] = self.job.analyse(t, None)
                        except Exception:
                            pass
            msg = adapter.write(batch, self.options.mode, self.options.name_fmt, log=self.log)
        except PermissionError:
            return  # still locked; try next tick
        except Exception as e:
            self.log(f"{APP_NAMES[key]}: could not write cues ({e})")
            return
        if key != "serato" or len(queued) > 1:
            self.log(msg)
        else:
            a = next(iter(queued.values()))
            self.log(f"Serato: cued {os.path.basename(a.path)}")
        self.done[loc].update(norm_path(p) for p in queued)
        queued.clear()
        self._save_state()

    def _report(self, running: set[str]):
        status = {}
        for key, loc in self.libraries:
            n_done, n_wait = len(self.done[loc]), len(self.pending[loc])
            state = "running" if key in running else "not running"
            text = f"{state} · {n_done} tracks cued"
            if n_wait:
                if key in WRITE_WHILE_RUNNING or key not in running:
                    text += f" · writing {n_wait}"
                else:
                    text += f" · {n_wait} ready, added when you quit {APP_NAMES[key]}"
            elif key in running:
                text += " · watching for new tracks"
            status[loc] = text
        self.on_status(status)
