"""rekordbox: round-trip through the official rekordbox XML bridge.

rekordbox's own database (master.db) is encrypted, so the supported way in is:
  1. rekordbox: File > Export Collection in xml format  -> rekordbox.xml
  2. CueScribe reads that file and writes  rekordbox_cuescribe.xml
  3. rekordbox: Preferences > Advanced > Database > rekordbox xml -> pick the
     new file, then in the sidebar "rekordbox xml" select All Tracks,
     right-click > Import To Collection (answer "Yes" to update cue info).
"""
from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote

from .base import Adapter, norm_path, place_cues

PREFIX = "file://localhost"


def location_to_path(loc: str) -> str:
    p = unquote(loc)
    if p.startswith(PREFIX):
        p = p[len(PREFIX):]
    elif p.startswith("file://"):
        p = p[len("file://"):]
    if len(p) > 2 and p[0] == "/" and p[2] == ":":  # /C:/Users/...
        p = p[1:]
    return os.path.normpath(p) if sys.platform == "win32" else p


def path_to_location(path: str) -> str:
    p = path.replace("\\", "/")
    if not p.startswith("/"):
        p = "/" + p
    return PREFIX + quote(p, safe="/:")


def find_exports() -> list[str]:
    home = os.path.expanduser("~")
    cands = [
        os.path.join(home, "Documents", "rekordbox", "rekordbox.xml"),
        os.path.join(home, "Desktop", "rekordbox.xml"),
        os.path.join(home, "Music", "rekordbox", "rekordbox.xml"),
        os.path.join(home, "Documents", "rekordbox.xml"),
    ]
    return [c for c in cands if os.path.isfile(c)]


class RekordboxAdapter(Adapter):
    name = "rekordbox"

    def __init__(self, location: str):
        super().__init__(location)
        self.tree = ET.parse(location)
        self.collection = self.tree.getroot().find("COLLECTION")
        if self.collection is None:
            raise ValueError("Not a rekordbox collection XML")
        self.by_path = {}
        for t in self.collection.findall("TRACK"):
            loc = t.get("Location", "")
            if loc:
                self.by_path[norm_path(location_to_path(loc))] = t

    def output_path(self) -> str:
        base, _ = os.path.splitext(self.location)
        return base + "_cuescribe.xml"

    def tracks(self) -> list[str]:
        return [location_to_path(t.get("Location")) for t in self.by_path.values()]

    def write(self, results, mode, name_fmt, log=print) -> str:
        n_tracks = n_cues = 0
        for path, a in results.items():
            t = self.by_path.get(norm_path(path))
            if t is None:
                continue
            marks = t.findall("POSITION_MARK")
            existing = {int(m.get("Num")): float(m.get("Start", 0)) for m in marks
                        if int(m.get("Num", "-1")) >= 0}
            placed = place_cues(a.cues, existing, mode, 240.0 / a.bpm)
            if not placed:
                continue
            if mode == "replace":
                for m in marks:
                    t.remove(m)
            for p in placed:
                r, g, b = p.cue.color
                for num in (p.slot, -1):  # hot cue + matching memory cue
                    attrs = {"Name": p.cue.name(name_fmt), "Type": "0",
                             "Start": f"{p.cue.time:.3f}", "Num": str(num)}
                    if num >= 0:
                        attrs.update(Red=str(r), Green=str(g), Blue=str(b))
                    ET.SubElement(t, "POSITION_MARK", attrs)
            n_tracks += 1
            n_cues += len(placed)
        out = self.output_path()
        ET.indent(self.tree, space="  ")
        self.tree.write(out, encoding="UTF-8", xml_declaration=True)
        return f"rekordbox: {n_cues} cues for {n_tracks} tracks -> {out}"

    def after_note(self) -> str:
        return ("rekordbox: Preferences > Advanced > Database > 'rekordbox xml' -> choose "
                f"{os.path.basename(self.output_path())}. Then in the sidebar open 'rekordbox xml' > "
                "All Tracks, select all, right-click > 'Import To Collection'.")
