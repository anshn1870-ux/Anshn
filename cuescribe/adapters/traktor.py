"""Traktor Pro: edits collection.nml directly (Traktor must be closed)."""
from __future__ import annotations

import glob
import os
import sys
import xml.etree.ElementTree as ET

from .base import Adapter, backup, norm_path, place_cues


def entry_path(entry: ET.Element) -> str | None:
    loc = entry.find("LOCATION")
    if loc is None:
        return None
    d = loc.get("DIR", "").replace("/:", "/")
    f = loc.get("FILE", "")
    vol = loc.get("VOLUME", "")
    if sys.platform == "win32" or (len(vol) == 2 and vol[1] == ":"):
        cands = [os.path.normpath(vol + d + f)]
    else:
        cands = [d + f, f"/Volumes/{vol}{d}{f}"]
    for c in cands:
        if os.path.exists(c):
            return c
    return cands[0]


def find_collections() -> list[str]:
    home = os.path.expanduser("~")
    found = glob.glob(os.path.join(home, "Documents", "Native Instruments", "Traktor*", "collection.nml"))
    return sorted(found, reverse=True)  # newest version first


class TraktorAdapter(Adapter):
    name = "Traktor Pro"

    def __init__(self, location: str):
        super().__init__(location)
        self.tree = ET.parse(location)
        coll = self.tree.getroot().find("COLLECTION")
        if coll is None:
            raise ValueError("Not a Traktor collection.nml")
        self.by_path = {}
        for e in coll.findall("ENTRY"):
            p = entry_path(e)
            if p:
                self.by_path[norm_path(p)] = (p, e)

    def tracks(self) -> list[str]:
        return [p for p, _ in self.by_path.values()]

    def write(self, results, mode, name_fmt, log=print) -> str:
        n_tracks = n_cues = 0
        for path, a in results.items():
            hit = self.by_path.get(norm_path(path))
            if not hit:
                continue
            e = hit[1]
            cues = e.findall("CUE_V2")
            existing = {int(c.get("HOTCUE")): float(c.get("START", 0)) / 1000
                        for c in cues if int(c.get("HOTCUE", "-1")) >= 0}
            if mode == "replace":
                # keep the beat-grid marker (TYPE 4), drop the other hot cues
                for c in cues:
                    if int(c.get("HOTCUE", "-1")) >= 0 and c.get("TYPE") != "4":
                        e.remove(c)
                existing = {int(c.get("HOTCUE")): float(c.get("START", 0)) / 1000
                            for c in cues if c.get("TYPE") == "4" and int(c.get("HOTCUE", "-1")) >= 0}
                placed = place_cues(a.cues, existing, "fill", 0.0)
            else:
                placed = place_cues(a.cues, existing, "fill", 240.0 / a.bpm)
            for p in placed:
                ET.SubElement(e, "CUE_V2", {
                    "NAME": p.cue.name(name_fmt), "DISPL_ORDER": "0", "TYPE": "0",
                    "START": f"{p.cue.time * 1000:.6f}", "LEN": "0.000000",
                    "REPEATS": "-1", "HOTCUE": str(p.slot),
                })
            if placed:
                n_tracks += 1
                n_cues += len(placed)
        bak = backup(self.location)
        log(f"  Traktor: backup saved to {bak}")
        with open(self.location, "wb") as fh:
            fh.write(b'<?xml version="1.0" encoding="UTF-8" standalone="no" ?>')
            self.tree.write(fh, encoding="UTF-8", xml_declaration=False)
        return f"Traktor: wrote {n_cues} cues into {n_tracks} tracks"

    def after_note(self) -> str:
        return "Traktor: start Traktor again; the cues are in your collection."
