import os
import shutil
import xml.etree.ElementTree as ET

from cuescribe import live
from cuescribe.adapters import serato
from cuescribe.engine import Options
from cuescribe.live import LiveConnector

from test_all import _rb_xml, _traktor_nml, lib  # noqa: F401  (fixture)


def _entries(nml):
    return ET.parse(nml).getroot().find("COLLECTION").findall("ENTRY")


def test_live_connect(lib, tmp_path, monkeypatch):
    monkeypatch.setenv("CUESCRIBE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(live, "SETTLE_SECONDS", 0)
    _, files, starts, _ = lib
    music = tmp_path / "music"
    music.mkdir()
    t1 = str(music / "one.mp3")
    shutil.copy(files["mp3"], t1)

    nml = str(tmp_path / "collection.nml")
    _traktor_nml(nml, t1)
    rb = str(tmp_path / "rekordbox.xml")
    _rb_xml(rb, t1)
    apps = {"traktor", "serato", "rekordbox"}
    lc = LiveConnector([("traktor", nml), ("serato", str(music)), ("rekordbox", rb)],
                       Options(lyrics=False), log=lambda s: None, process_lister=lambda: set(apps))
    statuses = []
    lc.on_status = statuses.append

    lc.tick()
    # Serato: cued straight away even though Serato is "running"
    assert len(serato.read_cues(t1)) >= 3
    # Traktor is running: nothing written into its collection yet
    assert [c.get("NAME") for c in _entries(nml)[0].findall("CUE_V2")] == ["AutoGrid"]
    assert "added when you quit Traktor" in statuses[-1][nml]
    # rekordbox: bridge XML already there
    assert os.path.exists(str(tmp_path / "rekordbox_cuescribe.xml"))

    apps.discard("traktor")  # user quits Traktor
    lc.tick()
    names = [c.get("NAME") for c in _entries(nml)[0].findall("CUE_V2")]
    assert "Drop" in names and "AutoGrid" in names
    assert "1 tracks cued" in statuses[-1][nml]

    # A new track appears in Serato's folder and rekordbox's export
    t2 = str(music / "two.mp3")
    shutil.copy(files["mp3"], t2)
    _rb_two = ET.parse(rb)
    coll = _rb_two.getroot().find("COLLECTION")
    from cuescribe.adapters.rekordbox import path_to_location
    ET.SubElement(coll, "TRACK", TrackID="2", Name="two", Location=path_to_location(t2))
    _rb_two.write(rb, encoding="UTF-8", xml_declaration=True)
    lc.tick()
    assert len(serato.read_cues(t2)) >= 3
    out = ET.parse(str(tmp_path / "rekordbox_cuescribe.xml")).getroot().find("COLLECTION")
    # both tracks keep their cues in the rebuilt bridge file
    for t in out.findall("TRACK"):
        assert any(m.get("Name") == "Drop" for m in t.findall("POSITION_MARK")), t.get("Name")

    # A restarted connector remembers what it already did
    lc2 = LiveConnector([("traktor", nml)], Options(lyrics=False), log=lambda s: None,
                        process_lister=lambda: set())
    lc2.tick()
    names2 = [c.get("NAME") for c in _entries(nml)[0].findall("CUE_V2")]
    assert names2 == names


def test_running_apps_matches_process_names(monkeypatch):
    class P:
        def __init__(self, n): self.info = {"name": n}
    import psutil
    procs = [P("Serato DJ Pro.exe"), P("rekordboxAgent.exe"), P("Traktor Pro 3"), P("VirtualDJ"), P("chrome.exe")]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
    assert live.running_apps() == {"serato", "traktor", "virtualdj"}
