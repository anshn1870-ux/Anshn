"""Serato DJ: cues live inside each audio file ("Serato Markers2" tag).

Track list comes from Serato's `_Serato_/database V2` (or any music folder).
Format reference: the community reverse-engineering in github.com/Holzhaus/serato-tags.
"""
from __future__ import annotations

import base64
import glob
import os
import struct
import sys

from ..audio_io import AUDIO_EXTENSIONS
from ..models import Cue, TrackAnalysis
from .base import Adapter, place_cues

GEOB_DESC = "Serato Markers2"
ENVELOPE = b"application/octet-stream\x00\x00" + GEOB_DESC.encode() + b"\x00"


# ------------------------------------------------------------------ Markers2 codec
def parse_markers2(data: bytes) -> list[tuple[str, bytes]]:
    """GEOB payload -> [(entry_name, entry_data)]."""
    if not data or data[:2] != b"\x01\x01":
        return []
    b64 = data[2:]
    if b"\x00" in b64:
        b64 = b64[: b64.index(b"\x00")]
    b64 = b64.replace(b"\n", b"")
    if len(b64) % 4 == 1:
        b64 += b"A=="
    else:
        b64 += b"=" * (-len(b64) % 4)
    try:
        raw = base64.b64decode(b64)
    except Exception:
        return []
    if raw[:2] != b"\x01\x01":
        return []
    out, i = [], 2
    while i < len(raw):
        end = raw.find(b"\x00", i)
        if end <= i:
            break
        name = raw[i:end].decode("ascii", "replace")
        if end + 5 > len(raw):
            break
        (length,) = struct.unpack(">I", raw[end + 1:end + 5])
        body = raw[end + 5:end + 5 + length]
        out.append((name, body))
        i = end + 5 + length
    return out


def dump_markers2(entries: list[tuple[str, bytes]]) -> bytes:
    payload = b"\x01\x01" + b"".join(
        name.encode("ascii") + b"\x00" + struct.pack(">I", len(body)) + body for name, body in entries
    ) + b"\x00"
    enc = bytearray(base64.b64encode(payload).replace(b"=", b"A"))
    i = 72
    while i < len(enc):
        enc.insert(i, 0x0A)
        i += 73
    return (b"\x01\x01" + bytes(enc)).ljust(470, b"\x00")


def cue_entry(slot: int, ms: int, rgb: tuple[int, int, int], name: str) -> tuple[str, bytes]:
    body = (b"\x00" + bytes([slot]) + struct.pack(">I", max(0, ms)) + b"\x00"
            + bytes(rgb) + b"\x00\x00" + name.encode("utf-8")[:255] + b"\x00")
    return ("CUE", body)


def decode_cue(body: bytes) -> tuple[int, int, str]:
    slot = body[1]
    (ms,) = struct.unpack(">I", body[2:6])
    name = body[12:].split(b"\x00", 1)[0].decode("utf-8", "replace")
    return slot, ms, name


# -------------------------------------------------------------- tag read / write
def _read_raw(path: str) -> bytes:
    import mutagen

    f = mutagen.File(path)
    if f is None or f.tags is None:
        return b""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".flac", ".ogg", ".opus"):
        vals = f.tags.get("serato_markers_v2") or f.tags.get("SERATO_MARKERS_V2")
        if not vals:
            return b""
        blob = base64.b64decode(_pad(vals[0].replace("\n", "")))
        return blob[len(ENVELOPE):] if blob.startswith(ENVELOPE) else b""
    if ext in (".m4a", ".mp4", ".alac", ".aac"):
        vals = f.tags.get("----:com.serato.dj:markersv2")
        if not vals:
            return b""
        blob = base64.b64decode(_pad(bytes(vals[0]).replace(b"\n", b"")))
        return blob[len(ENVELOPE):] if blob.startswith(ENVELOPE) else b""
    for key, frame in f.tags.items():  # ID3 (mp3, aiff, wav)
        if key.startswith("GEOB") and getattr(frame, "desc", "") == GEOB_DESC:
            return frame.data
    return b""


def _pad(b):
    if isinstance(b, str):
        b = b.encode()
    return b + b"=" * (-len(b) % 4)


def _write_raw(path: str, data: bytes) -> None:
    import mutagen
    from mutagen.id3 import GEOB, ID3

    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        try:
            tags = ID3(path)
        except Exception:
            tags = ID3()
        tags.delall(f"GEOB:{GEOB_DESC}")
        tags.add(GEOB(encoding=0, mime="application/octet-stream", desc=GEOB_DESC, data=data))
        tags.save(path, v2_version=4)
        return
    f = mutagen.File(path)
    if f is None:
        raise ValueError("unsupported file")
    if f.tags is None:
        f.add_tags()
    if ext in (".flac", ".ogg", ".opus"):
        f.tags["SERATO_MARKERS_V2"] = base64.b64encode(ENVELOPE + data).decode()
    elif ext in (".m4a", ".mp4", ".alac", ".aac"):
        from mutagen.mp4 import MP4FreeForm
        f.tags["----:com.serato.dj:markersv2"] = [MP4FreeForm(base64.b64encode(ENVELOPE + data))]
    else:  # aiff / wav carry ID3
        f.tags.delall(f"GEOB:{GEOB_DESC}")
        f.tags.add(GEOB(encoding=0, mime="application/octet-stream", desc=GEOB_DESC, data=data))
    f.save()


def read_cues(path: str) -> dict[int, tuple[int, str]]:
    """slot -> (ms, name) for the file's existing Serato hot cues."""
    out = {}
    for name, body in parse_markers2(_read_raw(path)):
        if name == "CUE" and len(body) >= 13:
            slot, ms, label = decode_cue(body)
            out[slot] = (ms, label)
    return out


def write_cues(path: str, analysis: TrackAnalysis, mode: str, name_fmt: str) -> int:
    entries = parse_markers2(_read_raw(path))
    existing = {decode_cue(b)[0]: decode_cue(b)[1] / 1000.0 for n, b in entries if n == "CUE" and len(b) >= 13}
    bar_len = 240.0 / analysis.bpm if analysis.bpm else 2.0
    placed = place_cues(analysis.cues, existing, mode, bar_len)
    if not placed:
        return 0
    if mode == "replace":
        entries = [(n, b) for n, b in entries if n != "CUE"]
    if not any(n == "COLOR" for n, _ in entries):
        entries.insert(0, ("COLOR", b"\x00\xff\xff\xff"))
    if not any(n == "BPMLOCK" for n, _ in entries):
        entries.append(("BPMLOCK", b"\x00"))
    for p in placed:
        entries.append(cue_entry(p.slot, int(round(p.cue.time * 1000)), p.cue.color, p.cue.name(name_fmt)))
    _write_raw(path, dump_markers2(entries))
    return len(placed)


# ------------------------------------------------------------------- database V2
def _records(data: bytes):
    i = 0
    while i + 8 <= len(data):
        tag = data[i:i + 4].decode("latin-1")
        (length,) = struct.unpack(">I", data[i + 4:i + 8])
        yield tag, data[i + 8:i + 8 + length]
        i += 8 + length


def database_tracks(db_path: str) -> list[str]:
    serato_dir = os.path.dirname(db_path)
    volume_root = os.path.dirname(serato_dir)
    with open(db_path, "rb") as fh:
        data = fh.read()
    # Paths are relative to the root of the drive the _Serato_ folder is on.
    if sys.platform == "win32":
        roots = [os.path.splitdrive(serato_dir)[0] + os.sep]
    else:
        roots = ["/"]
        if volume_root.startswith("/Volumes/"):
            roots.insert(0, "/".join(volume_root.split("/")[:3]))
    out = []
    for tag, body in _records(data):
        if tag != "otrk":
            continue
        for t2, b2 in _records(body):
            if t2 == "pfil":
                rel = b2.decode("utf-16-be").lstrip("/\\")
                for r in roots:
                    cand = os.path.join(r, rel)
                    if os.path.exists(cand):
                        out.append(cand)
                        break
                break
    return out


def find_databases() -> list[str]:
    home = os.path.expanduser("~")
    cands = [os.path.join(home, "Music", "_Serato_", "database V2")]
    if sys.platform == "darwin":
        cands += glob.glob("/Volumes/*/_Serato_/database V2")
    elif sys.platform == "win32":
        import string
        cands += [f"{d}:\\_Serato_\\database V2" for d in string.ascii_uppercase]
    return [c for c in cands if os.path.isfile(c)]


class SeratoAdapter(Adapter):
    name = "Serato DJ"
    writes_files = True

    def tracks(self) -> list[str]:
        if os.path.isdir(self.location):  # plain music folder
            out = []
            for root, _dirs, files in os.walk(self.location):
                out += [os.path.join(root, f) for f in files
                        if os.path.splitext(f)[1].lower() in AUDIO_EXTENSIONS]
            return sorted(out)
        return database_tracks(self.location)

    def write(self, results, mode, name_fmt, log=print) -> str:
        n_tracks = n_cues = 0
        for path, a in results.items():
            try:
                n = write_cues(path, a, mode, name_fmt)
            except Exception as e:  # keep going on a bad file
                log(f"  Serato: could not tag {os.path.basename(path)}: {e}")
                continue
            if n:
                n_tracks += 1
                n_cues += n
        return f"Serato: wrote {n_cues} cues into {n_tracks} files"

    def after_note(self) -> str:
        return ("Serato reads cues from the files: open Serato, select the tracks and use "
                "'Files > Rescan ID3 tags' (or just load them) to see the new cues.")
