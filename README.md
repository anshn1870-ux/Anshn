# CueScribe

**Automatic hot cues for DJs, named with the first two words sung at each cue.**

CueScribe opens your Serato, rekordbox, Traktor or VirtualDJ library, listens to every
track, and sets hot cues on the parts that matter: the first downbeat, where the
vocal comes in, the breakdown, the drop and the outro. Every cue goes on the bar
line and on the 8/16-bar phrase. It is named with the first two words sung there,
so you can see at a glance what each pad will play:

```
0:00.29  Start          (green)
0:31.27  Tonight we     (purple - breakdown, vocal starts)
0:46.75  Hold me        (red    - drop)
1:17.73  Outro          (yellow)
```

Parts with no vocals are named by section: *Start, Build, Drop, Break, Outro*.
You can also choose the format "Drop · Hold me".

Everything runs on your own computer. No audio leaves your machine.

---

## Install

| System | Download |
|---|---|
| Windows 10/11 (64-bit) | `CueScribe-Setup-x.y.z.exe`: run it and follow the installer |
| macOS Apple Silicon (M1–M4) | `CueScribe-macOS-apple-silicon.dmg`: drag CueScribe into Applications |
| macOS Intel | `CueScribe-macOS-intel.dmg` |

The installers come from the **Releases** page, which GitHub Actions builds
automatically (see *Building* below).

> The app isn't code-signed yet. **Windows:** on the SmartScreen warning, click *More info → Run anyway*.
> **macOS:** the first time, right-click the app, choose *Open*, then click *Open* again.

The first time you use lyric naming, CueScribe downloads its speech-recognition model
(about 150 MB for "base"). After that it works offline.

## How to use it

1. **Back up your library** (CueScribe backs up library files on its own, but backups are always good).
2. **Close your DJ software.** Traktor and VirtualDJ overwrite their library file when they quit.
3. Open CueScribe. It finds your libraries automatically. If it misses one, use the *Add…* buttons.
4. Pick your options:
   * **Keep my cues, fill empty pads** (default): your own cues stay as they are. CueScribe only uses empty pads and skips any spot within one bar of a cue you already set.
   * **Replace all hot cues**: overwrites the hot cues. Traktor's beat-grid marker is always kept.
   * **Accuracy**: `tiny`/`base` are fast; `small`/`medium` read lyrics better but are slower.
   * **Preview only**: analyse the tracks and show the cues without writing anything.
5. Click **Analyse & set cues**.

## Live Connect (stay connected while you DJ)

Click **Connect live** (or run `CueScribe --auto --live`). CueScribe stays open next to
your DJ software. It sees which DJ app is running, watches its library, and cues every
track you add automatically, with no button to press.

| App | When the new cues appear |
|---|---|
| **Serato DJ** | Straight away. Serato reads cues from the file when you load the track. |
| **rekordbox** | The `_cuescribe.xml` bridge updates straight away. Re-export your collection when you add tracks, then click *rekordbox xml* in the sidebar and import the new ones. |
| **Traktor / VirtualDJ** | Queued while the app is open, because both rewrite their library when they quit and would erase anything written meanwhile. CueScribe writes them a few seconds after you quit, and they're there next time you open it. |

The first time you connect, CueScribe also works through any tracks it hasn't cued yet
in the background. It remembers what it has done (`~/.cuescribe/live_state.json`).

**Why not a plugin?** Serato, rekordbox and Traktor have no plugin system for
third-party software. Live Connect is the closest thing that works with all of them.

### Per-app notes

| App | How CueScribe connects | After running |
|---|---|---|
| **Serato DJ** | Reads the track list from `Music/_Serato_/database V2` (also on external drives), or a music folder you pick. Writes the cues into each file's Serato tag, which is where Serato keeps them. | Open Serato. Cues appear when a track loads. To refresh, select the tracks and choose *Files → Rescan ID3 Tags*. |
| **rekordbox** | rekordbox's own database is encrypted, so CueScribe uses the official XML bridge. In rekordbox, choose *File → Export Collection in xml format*, then add that file in CueScribe. | CueScribe writes `<name>_cuescribe.xml` next to it. In rekordbox: *Preferences → Advanced → Database → rekordbox xml*, choose that file. In the sidebar, open *rekordbox xml → All Tracks*, select all, right-click → *Import To Collection*. Hot cues come with matching memory cues. |
| **Traktor Pro** | Edits `Documents/Native Instruments/Traktor x.y.z/collection.nml` (newest version). It makes a backup first. | Start Traktor. |
| **VirtualDJ** | Edits `Documents/VirtualDJ/database.xml` and the per-drive databases. It makes a backup first. | Start VirtualDJ. |

Backups are saved next to the original as `*.cuescribe-backup-YYYYMMDD-HHMMSS`.
To undo, rename the backup back to the original name.

## How the analysis works

1. **Beat grid.** It decodes the audio and fits one exact tempo and phase to the whole
   track, which suits fixed-tempo club music. It then finds the downbeat ("1") from where the music changes and where the kick hits hardest.
2. **Structure.** Each bar gets a fingerprint (timbre, harmony, loudness, low end).
   A self-similarity "novelty" curve marks the places where the track changes. Changes that land on the
   8/16-bar phrase grid get extra weight.
3. **Classification.** Energy and bass before and after each change decide whether it is a
   **Drop** (energy and bass come in), a **Break** (the kick drops out), a **Build** or an **Outro**.
4. **Lyrics.** A local Whisper model (faster-whisper) transcribes the vocals with
   word timings. This adds *vocal-in* cues where the singing starts after an instrumental
   section. CueScribe then listens again to a short clip at each cue, so the name is
   the first two words sung right there.
5. The 8 strongest cues, at least 4 bars apart, go onto the pads in time order,
   coloured by type.

Results are cached in `~/.cuescribe/cache`, so a second run on the same track is instant.

## Limitations

* Lyrics come from speech recognition. Busy mixes, heavy effects and non-English
  vocals can give wrong words. The *small* or *medium* model helps. These names are hints, not a perfect transcription.
* Tracks with a changing tempo (live recordings) fall back to the beat tracker's own beats,
  which can be less exact.
* For Serato, `.mp3/.aiff/.wav` use the standard GEOB tag. `.flac` and `.m4a` use Serato's
  base64 variant. Try these on a few copies first.
* Some MP3s are decoded with a few milliseconds' offset by certain DJ apps (encoder delay).
  CueScribe uses FFmpeg's sample-exact gapless decoding.

## Command line

The installed app also runs as a command-line tool:

```bash
CueScribe --auto --dry-run
```

```bash
CueScribe --traktor "~/Documents/Native Instruments/Traktor 3.11.0/collection.nml" --model small
```

```bash
CueScribe --rekordbox ~/Desktop/rekordbox.xml --names kind+words --replace
```

## Building from source

```bash
pip install -r requirements.txt pyinstaller
```

```bash
python -m cuescribe
```

```bash
python -m pytest -q tests
```

```bash
cd packaging && pyinstaller --noconfirm --distpath ../dist --workpath ../build cuescribe.spec
```

**Installers:** push this repository to GitHub and push a tag such as `v1.0.0`, or run the *Build installers*
workflow by hand. GitHub Actions tests the code, builds the Windows installer (Inno Setup)
and both macOS DMGs, then attaches them to a GitHub Release.

## Project layout

```
cuescribe/
  analysis.py        beat grid, downbeats, structure, cue selection
  lyrics.py          faster-whisper transcription with word timestamps
  engine.py          job runner, caching
  gui.py             desktop window
  cli.py             command line
  adapters/          serato.py  rekordbox.py  traktor.py  virtualdj.py
packaging/           PyInstaller spec, Inno Setup script, icons
tests/               synthetic-track tests for analysis and every connector
```
