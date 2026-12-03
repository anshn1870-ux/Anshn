"""VirtualDJ: edits database.xml directly (VirtualDJ must be closed).

VirtualDJ keeps one database in the home folder plus one at the root of each
external drive (<drive>/VirtualDJ/database.xml).
"""
from __future__ import annotations

import glob
import os
import sys
import xml.etree.ElementTree as ET

from .base import Adapter, backup, norm_path, place_cues


def find_databases() -> list[str]:
    home = os.path.expanduser("~")
    cands = [
        os.path.join(home, "Documents", "VirtualDJ", "database.xml"),
        os.path.join(home, "Library", "Application Support", "VirtualDJ", "database.xml"),
        os.path.join(home, "AppData", "Local", "VirtualDJ", "database.xml"),
    ]
    if sys.platform == "darwin":
        cands += glob.glob("/Volumes/*/VirtualDJ/database.xml")
    elif sys.platform == "win32":
        import string
        cands += [f"{d}:\\VirtualDJ\\database.xml" for d in string.ascii_uppercase]
    return [c for c in cands if os.path.isfile(c)]


def _is_cue(poi: ET.Element) -> bool:
    return poi.get("Type", "cue") == "cue" and poi.get("Num") is not None


class VirtualDJAdapter(Adapter):
    name = "VirtualDJ"

    def __init__(self, location: str):
        super().__init__(location)
        self.tree = ET.parse(location)
        self.by_path = {}
        for s in self.tree.getroot().findall("Song"):
            p = s.get("FilePath")
            if p:
                self.by_path[norm_path(p)] = (p, s)

    def tracks(self) -> list[str]:
        return [p for p, _ in self.by_path.values()]

    def write(self, results, mode, name_fmt, log=print) -> str:
        n_tracks = n_cues = 0
        for path, a in results.items():
            hit = self.by_path.get(norm_path(path))
            if not hit:
                continue
            song = hit[1]
            pois = [p for p in song.findall("Poi") if _is_cue(p)]
            existing = {int(p.get("Num")) - 1: float(p.get("Pos", 0)) for p in pois}
            placed = place_cues(a.cues, existing, mode, 240.0 / a.bpm)
            if not placed:
                continue
            if mode == "replace":
                for p in pois:
                    song.remove(p)
            for pc in placed:
                ET.SubElement(song, "Poi", {
                    "Name": pc.cue.name(name_fmt), "Pos": f"{pc.cue.time:.6f}",
                    "Num": str(pc.slot + 1), "Type": "cue",
                })
            n_tracks += 1
            n_cues += len(placed)
        bak = backup(self.location)
        log(f"  VirtualDJ: backup saved to {bak}")
        self.tree.write(self.location, encoding="UTF-8", xml_declaration=True)
        return f"VirtualDJ: wrote {n_cues} cues into {n_tracks} tracks"

    def after_note(self) -> str:
        return "VirtualDJ: start VirtualDJ again; the cues show on the waveform and pads."
