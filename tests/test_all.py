import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from synth import make_track  # noqa: E402

from cuescribe.adapters import open_adapter
from cuescribe.adapters import serato
from cuescribe.adapters.base import place_cues
from cuescribe.adapters.rekordbox import path_to_location
from cuescribe.analysis import analyze_track, two_word_hint
from cuescribe.engine import Job, Options
from cuescribe.models import Cue, Word


@pytest.fixture(scope="session")
def lib(tmp_path_factory):
    d = tmp_path_factory.mktemp("music")
    wav = str(d / "track.wav")
    starts, bar = make_track(wav, bpm=126, lead_in=0.4)
    files = {"wav": wav}
    for ext, args in (("mp3", ["-b:a", "192k"]), ("flac", []), ("m4a", ["-c:a", "aac", "-b:a", "160k"])):
        out = str(d / f"track.{ext}")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", wav, *args, out], check=True)
        files[ext] = out
    return d, files, dict(starts), bar


def test_analysis_finds_sections(lib):
    _, files, starts, bar = lib
    words = [Word(starts["drop"] + 0.2, starts["drop"] + 0.5, "Lift"),
             Word(starts["drop"] + 0.6, starts["drop"] + 0.9, "me,"),
             Word(starts["drop"] + 1.0, starts["drop"] + 1.2, "higher")]
    a = analyze_track(files["wav"], words=words)
    assert abs(a.bpm - 126) < 0.5
    got = {c.kind: c.time for c in a.cues}
    assert abs(got["start"] - starts["intro"]) < 0.05
    assert abs(got["break"] - starts["break"]) < 0.05
    assert abs(got["drop"] - starts["drop"]) < 0.05
    drop = next(c for c in a.cues if c.kind == "drop")
    assert drop.name() == "Lift me"
    assert drop.name("kind+words") == "Drop · Lift me"


def test_mp3_decode_alignment(lib):
    _, files, starts, _ = lib
    a = analyze_track(files["mp3"])
    drop = next(c for c in a.cues if c.kind == "drop")
    assert abs(drop.time - starts["drop"]) < 0.05


def test_two_word_hint():
    w = [Word(10, 10.3, "Don't"), Word(10.4, 10.6, "stop!"), Word(10.7, 11, "now")]
    assert two_word_hint(w, 10, 20) == "Don't stop"
    assert two_word_hint(w, 15, 20) == ""


def test_place_cues_fill_keeps_user_cues():
    cues = [Cue(0.5, "start"), Cue(30, "break"), Cue(45, "drop")]
    placed = place_cues(cues, {0: 0.6, 2: 80.0}, "fill", bar_len=1.9)
    assert [(p.slot, p.cue.kind) for p in placed] == [(1, "break"), (3, "drop")]
    assert len(place_cues(cues, {0: 0.6}, "replace", 1.9)) == 3


@pytest.mark.parametrize("ext", ["mp3", "flac", "m4a"])
def test_serato_roundtrip(lib, ext):
    _, files, _, _ = lib
    a = analyze_track(files["wav"])
    for c in a.cues:
        c.hint = "Hé ça"
    n = serato.write_cues(files[ext], a, "replace", "words")
    assert n == len(a.cues)
    back = serato.read_cues(files[ext])
    assert len(back) == n
    ms, name = back[0]
    assert abs(ms - a.cues[0].time * 1000) <= 1 and name == "Hé ça"
    # fill mode must not duplicate cues that already exist
    assert serato.write_cues(files[ext], a, "fill", "words") == 0
    # raw bytes follow the known Markers2 layout
    raw = serato._read_raw(files[ext])
    assert raw.startswith(b"\x01\x01") and len(raw) >= 470


def test_markers2_codec_preserves_unknown_entries():
    entries = [("COLOR", b"\x00\xff\xff\xff"), ("BPMLOCK", b"\x01"), serato.cue_entry(3, 12345, (1, 2, 3), "abc")]
    assert serato.parse_markers2(serato.dump_markers2(entries)) == entries


def _rb_xml(path, track):
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="rekordbox", Version="7.0.0", Company="AlphaTheta")
    coll = ET.SubElement(root, "COLLECTION", Entries="1")
    t = ET.SubElement(coll, "TRACK", TrackID="1", Name="track", Location=path_to_location(track))
    ET.SubElement(t, "POSITION_MARK", Name="mine", Type="0", Start="0.400", Num="0")
    ET.SubElement(root, "PLAYLISTS")
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def _traktor_nml(path, track):
    d, f = os.path.split(track)
    root = ET.Element("NML", VERSION="19")
    coll = ET.SubElement(root, "COLLECTION", ENTRIES="1")
    e = ET.SubElement(coll, "ENTRY", TITLE="track")
    ET.SubElement(e, "LOCATION", DIR=d.replace("/", "/:") + "/:", FILE=f, VOLUME="Macintosh HD", VOLUMEID="x")
    ET.SubElement(e, "CUE_V2", NAME="AutoGrid", DISPL_ORDER="0", TYPE="4", START="400.0", LEN="0", REPEATS="-1", HOTCUE="0")
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def _vdj_xml(path, track):
    root = ET.Element("VirtualDJ_Database", Version="2024")
    s = ET.SubElement(root, "Song", FilePath=track, FileSize="1")
    ET.SubElement(s, "Poi", Pos="0.4", Type="beatgrid", Bpm="0.47")
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def test_end_to_end_all_apps(lib, tmp_path, monkeypatch):
    monkeypatch.setenv("CUESCRIBE_HOME", str(tmp_path / "home"))
    _, files, starts, _ = lib
    track = files["mp3"]
    rb, nml, vdj = str(tmp_path / "rekordbox.xml"), str(tmp_path / "collection.nml"), str(tmp_path / "database.xml")
    _rb_xml(rb, track)
    _traktor_nml(nml, track)
    _vdj_xml(vdj, track)
    ads = [open_adapter("rekordbox", rb), open_adapter("traktor", nml), open_adapter("virtualdj", vdj)]
    assert all(ad.tracks() == [track] for ad in ads)
    res = Job(ads, Options(lyrics=False, mode="fill")).run()
    assert track in res

    out = ET.parse(str(tmp_path / "rekordbox_cuescribe.xml")).getroot()
    marks = out.find("COLLECTION/TRACK").findall("POSITION_MARK")
    hot = [m for m in marks if m.get("Num") != "-1"]
    assert hot[0].get("Name") == "mine"            # user's cue untouched
    assert "Drop" in [m.get("Name") for m in hot]
    assert len([m for m in marks if m.get("Num") == "-1"]) == len(hot) - 1

    e = ET.parse(nml).getroot().find("COLLECTION/ENTRY")
    cues = e.findall("CUE_V2")
    assert cues[0].get("NAME") == "AutoGrid" and cues[0].get("HOTCUE") == "0"
    drop = next(c for c in cues if c.get("NAME") == "Drop")
    assert abs(float(drop.get("START")) / 1000 - starts["drop"]) < 0.05
    assert any(f.startswith("collection.nml.cuescribe-backup") for f in os.listdir(tmp_path))

    pois = ET.parse(vdj).getroot().find("Song").findall("Poi")
    assert pois[0].get("Type") == "beatgrid"
    assert [p.get("Num") for p in pois[1:]] == [str(i) for i in range(1, len(pois))]
