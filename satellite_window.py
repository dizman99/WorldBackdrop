import json
import os
import time
import tkinter as tk
from tkinter import ttk

import backdrop
from i18n import tr

INFO_FILE = os.path.join(backdrop.APP_DIR, "satellites_info.json")
BG, PANEL, FG, DIM, SEL = "#0e1624", "#121c2e", "#e8eefc", "#8fa3c4", "#2a4a7a"
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(deg):
    return tr(COMPASS[int(((deg % 360.0) + 22.5) // 45) % 8])


class SatelliteWindow(tk.Toplevel):
    def __init__(self, master, select_id=None):
        super().__init__(master)
        self.title(tr("World Backdrop – Satellites"))
        self.geometry("900x560")
        self.minsize(640, 400)
        self.configure(bg=BG)
        self.items = []
        self.home = None
        self.current = None

        pw = tk.PanedWindow(self, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True)
        left = tk.Frame(pw, bg=PANEL)
        self.lb = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground=SEL,
                             selectforeground="#ffffff", activestyle="none", bd=0,
                             highlightthickness=0, font=("Segoe UI", 11), exportselection=False)
        self.lb.pack(fill="both", expand=True)
        right = tk.Frame(pw, bg=BG)
        bar = tk.Frame(right, bg=BG)
        bar.pack(side="bottom", fill="x", padx=18, pady=12)
        ttk.Button(bar, text=tr("Reload list"), command=self.reload).pack(side="left")
        ttk.Button(bar, text=tr("Close"), command=self.destroy).pack(side="right")
        self.txt = tk.Text(right, wrap="word", bg=BG, fg=FG, bd=0, highlightthickness=0,
                           padx=22, pady=18, font=("Segoe UI", 12), state="disabled",
                           cursor="arrow")
        self.txt.pack(fill="both", expand=True)
        self.txt.tag_configure("title", font=("Segoe UI", 18, "bold"), spacing3=8)
        self.txt.tag_configure("label", foreground=DIM, font=("Segoe UI", 11, "bold"),
                               spacing1=8)
        self.txt.tag_configure("vis", foreground="#9be37a")
        self.txt.tag_configure("body", spacing1=2, spacing3=4)
        pw.add(left, width=200, minsize=140)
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
            with open(INFO_FILE, encoding="utf-8") as f:
                data = json.load(f)
            self.items = data.get("sats", [])
            self.home = data.get("home")
        except Exception:
            self.items, self.home = [], None
        if select_id is None and self.current:
            select_id = self.current["key"]
        self.lb.delete(0, "end")
        for it in self.items:
            self.lb.insert("end", it["name"])
        if not self.items:
            self.current = None
            self._show_text(tr("No satellite data yet."), [])
            return
        idx = next((i for i, it in enumerate(self.items) if it["key"] == select_id), 0)
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(idx)
        self.show(self.items[idx])

    def on_select(self, _e=None):
        sel = self.lb.curselection()
        if sel:
            self.show(self.items[sel[0]])

    def show(self, it):
        self.current = it
        rows = [(tr("Position"), f"{it['lat']:.1f}° / {it['lon']:.1f}°"),
                (tr("Altitude"), f"{it['alt']:.0f} km")]
        if self.home:
            place = f" ({self.home[2]})" if len(self.home) > 2 and self.home[2] else ""
            rows.append((tr("Passes over {lat:.2f}°, {lon:.2f}°{place}",
                            lat=self.home[0], lon=self.home[1], place=place), None))
            now = time.time()
            passes = [p for p in it.get("passes", []) if p["end"] > now]
            if not passes:
                rows.append(("", tr("No passes in the next 5 days.")))
            for p in passes:
                a = time.strftime(tr("%m-%d %H:%M"), time.localtime(p["start"]))
                b = time.strftime("%H:%M", time.localtime(p["end"]))
                line = (f"{a} – {b}   {tr('max.')} {p['max_el']:.0f}°   "
                        f"{compass(p['az0'])} → {compass(p['az1'])}   ")
                line += tr("visible") if p["visible"] else tr("not visible (daylight or Earth's shadow)")
                rows.append(("", (line, p["visible"])))
        else:
            rows.append(("", tr("No location set. Enter your coordinates in the satellite "
                                "settings or set a home place under Travel destinations.")))
        self._show_text(it["name"], rows)

    def _show_text(self, title, rows):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("end", title + "\n", "title")
        for label, value in rows:
            if value is None:
                self.txt.insert("end", label + "\n", "label")
            elif isinstance(value, tuple):
                self.txt.insert("end", value[0] + "\n", "vis" if value[1] else "body")
            elif label:
                self.txt.insert("end", label + "\n", "label")
                self.txt.insert("end", value + "\n", "body")
            else:
                self.txt.insert("end", value + "\n", "body")
        self.txt.config(state="disabled")
