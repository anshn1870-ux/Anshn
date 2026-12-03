"""Desktop window for CueScribe (Tkinter, ships with Python on Win/Mac)."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .adapters import detect, open_adapter
from .engine import Job, Options

APP_LABELS = {"serato": "Serato DJ", "rekordbox": "rekordbox", "traktor": "Traktor Pro", "virtualdj": "VirtualDJ"}
CLOSE_FIRST = {"traktor", "virtualdj", "serato"}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"CueScribe {__version__} — automatic hot cues")
        self.geometry("980x780")
        self.minsize(820, 560)
        self.q: queue.Queue = queue.Queue()
        self.job: Job | None = None
        self.libraries: list[dict] = []  # {key, path, var}
        self._build()
        self._rescan()
        self.after(100, self._drain)

    # ------------------------------------------------------------------ layout
    def _build(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names() and sys.platform.startswith("linux"):
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"), padding=8)

        top = ttk.Frame(self, padding=(14, 12, 14, 4))
        top.pack(fill="x")
        ttk.Label(top, text="CueScribe", style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="  finds the drops, breaks & vocals in every track and names each hot cue "
                            "with the first two words sung there").pack(side="left")

        # Libraries
        lib = ttk.LabelFrame(self, text="1. DJ software found on this computer", padding=10)
        lib.pack(fill="x", padx=14, pady=6)
        self.lib_frame = ttk.Frame(lib)
        self.lib_frame.pack(fill="x")
        btns = ttk.Frame(lib)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Rescan", command=self._rescan).pack(side="left")
        ttk.Button(btns, text="Add rekordbox XML…", command=lambda: self._add_file("rekordbox", "rekordbox collection XML", "*.xml")).pack(side="left", padx=4)
        ttk.Button(btns, text="Add Serato music folder…", command=self._add_folder).pack(side="left", padx=4)
        ttk.Button(btns, text="Add Traktor collection.nml…", command=lambda: self._add_file("traktor", "Traktor collection", "*.nml")).pack(side="left", padx=4)
        ttk.Button(btns, text="Add VirtualDJ database.xml…", command=lambda: self._add_file("virtualdj", "VirtualDJ database", "*.xml")).pack(side="left", padx=4)

        # Options
        opt = ttk.LabelFrame(self, text="2. Options", padding=10)
        opt.pack(fill="x", padx=14, pady=6)
        self.max_cues = tk.IntVar(value=8)
        self.mode = tk.StringVar(value="fill")
        self.names = tk.StringVar(value="words")
        self.lyrics = tk.BooleanVar(value=True)
        self.model = tk.StringVar(value="base")
        self.dry = tk.BooleanVar(value=False)
        r = ttk.Frame(opt); r.pack(fill="x")
        ttk.Label(r, text="Hot cues per track").pack(side="left")
        ttk.Spinbox(r, from_=1, to=8, width=4, textvariable=self.max_cues).pack(side="left", padx=(4, 18))
        ttk.Radiobutton(r, text="Keep my cues, fill empty pads", value="fill", variable=self.mode).pack(side="left")
        ttk.Radiobutton(r, text="Replace all hot cues", value="replace", variable=self.mode).pack(side="left", padx=(8, 0))
        r2 = ttk.Frame(opt); r2.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(r2, text="Read lyrics for cue names", variable=self.lyrics).pack(side="left")
        ttk.Label(r2, text="  accuracy").pack(side="left")
        ttk.Combobox(r2, values=["tiny", "base", "small", "medium"], width=8, state="readonly",
                     textvariable=self.model).pack(side="left", padx=(4, 18))
        ttk.Label(r2, text="Cue name").pack(side="left")
        ttk.Combobox(r2, values=["words", "kind+words", "kind"], width=11, state="readonly",
                     textvariable=self.names).pack(side="left", padx=(4, 18))
        ttk.Checkbutton(r2, text="Preview only (don't write)", variable=self.dry).pack(side="left")

        # Run
        run = ttk.Frame(self, padding=(14, 4))
        run.pack(fill="x")
        self.go = ttk.Button(run, text="▶  Analyse & set cues", style="Accent.TButton", command=self._start)
        self.go.pack(side="left")
        self.stop = ttk.Button(run, text="Stop", command=self._stop, state="disabled")
        self.stop.pack(side="left", padx=8)
        self.status = ttk.Label(run, text="Ready")
        self.status.pack(side="left", padx=8)
        live = ttk.LabelFrame(self, text="3. Live Connect: stay connected while you DJ", padding=10)
        live.pack(fill="x", padx=14, pady=6)
        self.live_btn = ttk.Button(live, text="Connect live", style="Accent.TButton", command=self._toggle_live)
        self.live_btn.pack(side="left", anchor="n")
        self.live_status = ttk.Label(live, justify="left", text=(
            "Off. When connected, CueScribe sees which DJ app is open and cues every track you add.\n"
            "Serato and rekordbox get the cues straight away; Traktor and VirtualDJ get them when you quit them."))
        self.live_status.pack(side="left", padx=12, anchor="w")
        self.live = None

        self.bar = ttk.Progressbar(self, mode="determinate")
        self.bar.pack(fill="x", padx=14, pady=4)

        # Results + log
        pane = ttk.PanedWindow(self, orient="vertical")
        pane.pack(fill="both", expand=True, padx=14, pady=(4, 12))
        tf = ttk.Frame(pane)
        self.tree = ttk.Treeview(tf, columns=("bpm", "time", "kind", "name"), show="tree headings")
        for col, txt, w in (("#0", "Track / cue", 330), ("bpm", "BPM", 60), ("time", "Position", 80),
                            ("kind", "Section", 80), ("name", "Cue name", 240)):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, stretch=(col in ("#0", "name")))
        sb = ttk.Scrollbar(tf, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        pane.add(tf, weight=3)
        self.logbox = tk.Text(pane, height=8, wrap="word", font=("Consolas", 9))
        pane.add(self.logbox, weight=1)

    # --------------------------------------------------------------- libraries
    def _render_libs(self):
        for w in self.lib_frame.winfo_children():
            w.destroy()
        if not self.libraries:
            ttk.Label(self.lib_frame, text="Nothing detected automatically — use the buttons below to add your library.").pack(anchor="w")
        for lib in self.libraries:
            row = ttk.Frame(self.lib_frame)
            row.pack(fill="x", pady=1)
            ttk.Checkbutton(row, variable=lib["var"], text=APP_LABELS[lib["key"]], width=14).pack(side="left")
            ttk.Label(row, text=lib["path"], foreground="#666").pack(side="left")

    def _rescan(self):
        known = {(l["key"], l["path"]) for l in self.libraries}
        for key, path in detect():
            if (key, path) not in known:
                self.libraries.append({"key": key, "path": path, "var": tk.BooleanVar(value=True)})
        self._render_libs()

    def _add(self, key, path):
        if path and all(l["path"] != path for l in self.libraries):
            self.libraries.append({"key": key, "path": path, "var": tk.BooleanVar(value=True)})
            self._render_libs()

    def _add_file(self, key, label, pattern):
        if key == "rekordbox":
            messagebox.showinfo("rekordbox", "In rekordbox choose File > Export Collection in xml format, "
                                             "then pick that file here.")
        self._add(key, filedialog.askopenfilename(title=label, filetypes=[(label, pattern), ("All files", "*.*")]))

    def _add_folder(self):
        self._add("serato", filedialog.askdirectory(title="Music folder used by Serato"))

    # ---------------------------------------------------------------------- run
    def _start(self):
        chosen = [l for l in self.libraries if l["var"].get()]
        if not chosen:
            messagebox.showwarning("CueScribe", "Pick at least one library.")
            return
        if not self.dry.get():
            apps = sorted({APP_LABELS[l["key"]] for l in chosen if l["key"] in CLOSE_FIRST})
            if apps and not messagebox.askokcancel(
                    "Close your DJ software",
                    f"Please close {', '.join(apps)} before continuing.\n\n"
                    "Library files are backed up first. Continue?"):
                return
        adapters = []
        for l in chosen:
            try:
                adapters.append(open_adapter(l["key"], l["path"]))
            except Exception as e:
                self._log(f"{APP_LABELS[l['key']]}: cannot open {l['path']}: {e}")
        if not adapters:
            return
        opts = Options(max_cues=int(self.max_cues.get()), mode=self.mode.get(), name_fmt=self.names.get(),
                       lyrics=self.lyrics.get(), lyrics_model=self.model.get(), dry_run=self.dry.get())
        self.tree.delete(*self.tree.get_children())
        self.job = Job(adapters, opts,
                       log=lambda s: self.q.put(("log", s)),
                       progress=lambda i, n, name: self.q.put(("prog", (i, n, name))),
                       on_result=lambda a: self.q.put(("result", a)))
        self.go.configure(state="disabled")
        self.stop.configure(state="normal")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            self.job.run()
        except Exception as e:
            self.q.put(("log", f"Error: {e}"))
        self.q.put(("done", None))

    def _stop(self):
        if self.job:
            self.job.stop_event.set()
            self.status.configure(text="Stopping after current track…")

    # ------------------------------------------------------------ live connect
    def _toggle_live(self):
        if self.live is not None:
            self.live.stop()
            self.live = None
            self.live_btn.configure(text="Connect live")
            self.go.configure(state="normal")
            self.live_status.configure(text="Disconnected.")
            return
        chosen = [l for l in self.libraries if l["var"].get()]
        if not chosen:
            messagebox.showwarning("CueScribe", "Pick at least one library.")
            return
        from .live import LiveConnector
        opts = Options(max_cues=int(self.max_cues.get()), mode=self.mode.get(), name_fmt=self.names.get(),
                       lyrics=self.lyrics.get(), lyrics_model=self.model.get())
        self.live_labels = {l["path"]: APP_LABELS[l["key"]] for l in chosen}
        self.live = LiveConnector([(l["key"], l["path"]) for l in chosen], opts,
                                  log=lambda s: self.q.put(("log", s)),
                                  on_status=lambda st: self.q.put(("live", st)),
                                  on_result=lambda a: self.q.put(("result", a)))
        self.live.start()
        self.live_btn.configure(text="Disconnect")
        self.go.configure(state="disabled")
        self.live_status.configure(text="Connecting… reading your libraries.")

    # ---------------------------------------------------------- queue → widgets
    def _log(self, s):
        self.logbox.insert("end", s + "\n")
        self.logbox.see("end")

    def _drain(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self._log(val)
                elif kind == "prog":
                    i, n, name = val
                    self.bar.configure(maximum=max(n, 1) + 1e-6, value=i)
                    self.status.configure(text=f"{i}/{n}  {name}" if name else f"{n} tracks analysed")
                elif kind == "result":
                    a = val
                    node = self.tree.insert("", "end", text=os.path.basename(a.path), values=(f"{a.bpm:.1f}", "", "", ""))
                    for c in a.cues:
                        m, s = divmod(c.time, 60)
                        self.tree.insert(node, "end", text="", values=("", f"{int(m)}:{s:05.2f}", c.kind, c.name(self.names.get())))
                elif kind == "live":
                    if self.live is not None:
                        self.live_status.configure(text="\n".join(
                            f"● {self.live_labels.get(loc, '?')}: {txt}" for loc, txt in val.items()))
                elif kind == "done":
                    self.go.configure(state="normal")
                    self.stop.configure(state="disabled")
                    self.status.configure(text="Done")
        except queue.Empty:
            pass
        self.after(100, self._drain)


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
