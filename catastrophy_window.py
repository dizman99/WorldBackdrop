import json
import os
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

import backdrop
from i18n import tr

CAT_FILE = os.path.join(backdrop.APP_DIR, "catastrophy_events.json")
BG, PANEL, FG, DIM, SEL = "#0e1624", "#121c2e", "#e8eefc", "#8fa3c4", "#2a4a7a"
CAT_TITLE = {"flood": "Flood", "drought": "Drought", "fire": "Wildfire", "war": "Armed conflict"}
CAT_COL = {"flood": "#28c8eb", "drought": "#dea63c", "fire": "#ff5f28", "war": "#d73796"}


class CatastrophyWindow(tk.Toplevel):
    def __init__(self, master, select_id=None):
        super().__init__(master)
        self.title(tr("World Backdrop – Crisis areas"))
        self.geometry("1040x640")
        self.minsize(760, 440)
        self.configure(bg=BG)
        self.items = []
        self.current = None

        pw = tk.PanedWindow(self, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True)

        left = tk.Frame(pw, bg=PANEL)
        self.lb = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground=SEL,
                             selectforeground="#ffffff", activestyle="none", bd=0,
                             highlightthickness=0, font=("Segoe UI", 10),
                             exportselection=False)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lb.pack(side="left", fill="both", expand=True)

        right = tk.Frame(pw, bg=BG)
        bar = tk.Frame(right, bg=BG)
        bar.pack(side="bottom", fill="x", padx=18, pady=12)
        ttk.Button(bar, text=tr("Open in browser"), command=self.open_link).pack(side="left")
        ttk.Button(bar, text=tr("Reload list"), command=self.reload).pack(side="left", padx=8)
        ttk.Button(bar, text=tr("Close"), command=self.destroy).pack(side="right")
        self.txt = tk.Text(right, wrap="word", bg=BG, fg=FG, bd=0, highlightthickness=0,
                           padx=22, pady=18, font=("Segoe UI", 12), state="disabled",
                           cursor="arrow")
        self.txt.pack(fill="both", expand=True)
        self.txt.tag_configure("title", font=("Segoe UI", 18, "bold"), spacing3=8)
        self.txt.tag_configure("meta", foreground=DIM, font=("Segoe UI", 10), spacing3=14)
        self.txt.tag_configure("label", foreground=DIM, font=("Segoe UI", 11, "bold"))
        self.txt.tag_configure("body", spacing1=2, spacing2=4, spacing3=6)

        pw.add(left, width=400, minsize=240)
        pw.add(right, minsize=360)
        self.lb.bind("<<ListboxSelect>>", self.on_select)
        self.reload(select_id)
        self.after(60000, self._auto)

    def _auto(self):
        try:
            if not self.winfo_exists():
                return
            self.reload(self.current["key"] if self.current else None)
            self.after(60000, self._auto)
        except tk.TclError:
            pass

    def reload(self, select_id=None):
        try:
            with open(CAT_FILE, encoding="utf-8") as f:
                data = json.load(f)
            self.items = sorted(data.get("events", []),
                                key=lambda e: (e["level"] != "red", -e.get("score", 0)))
        except Exception:
            self.items = []
        if select_id is None and self.current:
            select_id = self.current["key"]
        self.lb.delete(0, "end")
        for e in self.items:
            lvl = tr("Red") if e["level"] == "red" else tr("Orange")
            self.lb.insert("end", f"[{lvl}]  {tr(CAT_TITLE[e['cat']])}: {e['title']}")
        if not self.items:
            self.current = None
            self._set(tr("No crisis areas loaded yet."), "", [], "")
            return
        idx = next((i for i, e in enumerate(self.items) if e["key"] == select_id), 0)
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(idx)
        self.lb.see(idx)
        self.show(self.items[idx])

    def on_select(self, _e=None):
        sel = self.lb.curselection()
        if sel:
            self.show(self.items[sel[0]])

    def show(self, e):
        self.current = e
        lvl = tr("Red") if e["level"] == "red" else tr("Orange")
        self._set(f"{tr(CAT_TITLE[e['cat']])}: {e['title']}", lvl, e.get("info", []),
                  CAT_COL.get(e["cat"], FG))

    def _set(self, title, meta, info, color):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.tag_configure("title", foreground=color or FG)
        self.txt.insert("end", title + "\n", "title")
        self.txt.insert("end", meta + "\n", "meta")
        for label, value in info:
            if value:
                self.txt.insert("end", label + "\n", "label")
                self.txt.insert("end", str(value) + "\n", "body")
        self.txt.config(state="disabled")

    def open_link(self):
        if self.current and self.current.get("link"):
            webbrowser.open(self.current["link"])
