"""Command-line interface: `cuescribe --help`."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .adapters import detect, open_adapter
from .engine import Job, Options


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cuescribe", description="Auto-set hot cues named with the first two sung words.")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--serato", metavar="PATH", action="append", default=[], help="Serato 'database V2' file or a music folder")
    ap.add_argument("--rekordbox", metavar="XML", action="append", default=[], help="collection exported from rekordbox as XML")
    ap.add_argument("--traktor", metavar="NML", action="append", default=[], help="Traktor collection.nml")
    ap.add_argument("--virtualdj", metavar="XML", action="append", default=[], help="VirtualDJ database.xml")
    ap.add_argument("--auto", action="store_true", help="use every library detected on this computer")
    ap.add_argument("--max-cues", type=int, default=8)
    ap.add_argument("--replace", action="store_true", help="overwrite existing hot cues (default: only fill empty slots)")
    ap.add_argument("--names", choices=["words", "kind+words", "kind"], default="words")
    ap.add_argument("--no-lyrics", action="store_true")
    ap.add_argument("--model", default="base", help="tiny | base | small | medium, or a folder with a downloaded model")
    ap.add_argument("--language", default=None, help="e.g. en, es, hi (default: auto)")
    ap.add_argument("--live", action="store_true", help="stay connected: cue new tracks as you add them (Ctrl+C to stop)")
    ap.add_argument("--dry-run", action="store_true", help="analyse and print cues, write nothing")
    a = ap.parse_args(argv)

    targets = [(k, p) for k in ("serato", "rekordbox", "traktor", "virtualdj") for p in getattr(a, k)]
    if a.auto:
        targets += detect()
    if not targets:
        found = detect()
        print("Nothing selected. Libraries found on this computer:" if found else "No DJ libraries found.")
        for k, p in found:
            print(f"  --{k} \"{p}\"")
        return 1

    adapters = []
    for k, p in targets:
        try:
            adapters.append(open_adapter(k, p))
        except Exception as e:
            print(f"{k}: cannot open {p}: {e}", file=sys.stderr)

    def show(an):
        print(f"  {an.bpm:6.1f} BPM  {an.path}")
        for c in an.cues:
            m, s = divmod(c.time, 60)
            print(f"      {int(m):02d}:{s:05.2f}  {c.kind:6s}  {c.name(a.names)}")

    if a.live:
        from .live import LiveConnector
        opts = Options(max_cues=a.max_cues, mode="replace" if a.replace else "fill", name_fmt=a.names,
                       lyrics=not a.no_lyrics, lyrics_model=a.model, language=a.language)
        lc = LiveConnector([(k, p) for k, p in targets], opts, on_result=show,
                           on_status=lambda st: print("   " + " | ".join(st.values())))
        lc.start()
        try:
            while lc.is_alive():
                lc.join(1)
        except KeyboardInterrupt:
            lc.stop()
        return 0

    opts = Options(max_cues=a.max_cues, mode="replace" if a.replace else "fill", name_fmt=a.names,
                   lyrics=not a.no_lyrics, lyrics_model=a.model, language=a.language, dry_run=a.dry_run)
    Job(adapters, opts, log=print, on_result=show).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
