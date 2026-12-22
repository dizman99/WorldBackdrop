import json
import os
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

import backdrop
from i18n import tr

NEWS_FILE = os.path.join(backdrop.APP_DIR, "news_items.json")
BG, PANEL, FG, DIM, SEL = "#0e1624", "#121c2e", "#e8eefc", "#8fa3c4", "#2a4a7a"


class NewsWindow(tk.Toplevel):
    def __init__(self, master, select_id=None):
        super().__init__(master)
        self.title(tr("World Backdrop – News"))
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
        self.txt.tag_configure("body", spacing1=2, spacing2=4)

        pw.add(left, width=400, minsize=240)
        pw.add(right, minsize=360)
        self.lb.bind("<<ListboxSelect>>", self.on_select)
        self.reload(select_id)
        self.after(60000, self._auto)

    def _auto(self):
        try:
            if not self.winfo_exists():
                return
            self.reload(self.current["id"] if self.current else None)
            self.after(60000, self._auto)
        except tk.TclError:
            pass

    def reload(self, select_id=None):
        try:
            with open(NEWS_FILE, encoding="utf-8") as f:
                self.items = sorted(json.load(f).get("items", []), key=lambda i: -i["ts"])
        except Exception:
            self.items = []
        if select_id is None and self.current:
            select_id = self.current["id"]
        self.lb.delete(0, "end")
        for it in self.items:
            self.lb.insert("end", f"[{it['lang'].upper()}]  {it['title']}")
        if not self.items:
            self.current = None
            self._set(tr("No news loaded yet."), "", "")
            return
        idx = next((i for i, it in enumerate(self.items) if it["id"] == select_id), 0)
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(idx)
        self.lb.see(idx)
        self.show(self.items[idx])

    def on_select(self, _e=None):
        sel = self.lb.curselection()
        if sel:
            self.show(self.items[sel[0]])

    def show(self, it):
        self.current = it
        if it.get("place"):
            place = (tr("approx. ") if it.get("approx") else "") + it["place"]
        else:
            place = tr("no location")
        date = time.strftime(tr("%Y-%m-%d, %H:%M"), time.localtime(it["ts"]))
        self._set(it["title"], f"{it['source']}  ·  {place}  ·  {date}",
                  it.get("summary") or tr("(The feed contains no summary.)"))

    def _set(self, title, meta, body):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("end", title + "\n", "title")
        self.txt.insert("end", meta + "\n", "meta")
        self.txt.insert("end", body, "body")
        self.txt.config(state="disabled")

    def open_link(self):
        if self.current and self.current.get("link"):
            webbrowser.open(self.current["link"])
