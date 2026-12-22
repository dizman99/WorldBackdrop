import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import backdrop
import geocode
from i18n import tr

TRAVEL_FILE = os.path.join(backdrop.APP_DIR, "travel_places.json")
ERR_NOT_FOUND = "not found - please check the spelling"
ERR_NETWORK = "Network error"


def load_data():
    try:
        with open(TRAVEL_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("home", None)
    d.setdefault("places", [])
    return d


def new_entry(region, place):
    return {"region": region.strip(), "place": place.strip(), "lat": None, "lon": None, "found": ""}


class TravelWindow(tk.Toplevel):
    def __init__(self, master, on_saved=None):
        super().__init__(master)
        self.title(tr("World Backdrop – Travel destinations"))
        self.geometry("860x580")
        self.minsize(680, 460)
        self.on_saved = on_saved
        self.q = queue.Queue()
        self.busy = False

        data = load_data()
        self.places = list(data["places"])
        self.home = data["home"]

        pad = {"padx": 10, "pady": 4}
        ttk.Label(self, text=tr("First enter where you live, then your travel destinations. "
                                "The left field takes the larger area (country or region), "
                                "the right field the place. No coordinates needed."),
                  wraplength=820, justify="left").pack(anchor="w", **pad)

        hf = ttk.LabelFrame(self, text=tr("Home"))
        hf.pack(fill="x", **pad)
        self.home_region = tk.StringVar(value=(self.home or {}).get("region", ""))
        self.home_place = tk.StringVar(value=(self.home or {}).get("place", ""))
        ttk.Label(hf, text=tr("Country / region")).grid(row=0, column=0, padx=6, pady=4, sticky="w")
        ttk.Entry(hf, textvariable=self.home_region, width=26).grid(row=0, column=1, padx=6)
        ttk.Label(hf, text=tr("Place")).grid(row=0, column=2, padx=6, sticky="w")
        ttk.Entry(hf, textvariable=self.home_place, width=26).grid(row=0, column=3, padx=6)
        self.home_info = ttk.Label(hf, text=tr((self.home or {}).get("found", "")))
        self.home_info.grid(row=0, column=4, padx=10, sticky="w")

        tf = ttk.Frame(self)
        tf.pack(fill="both", expand=True, **pad)
        self.tree = ttk.Treeview(tf, columns=("region", "place", "found"), show="headings",
                                 selectmode="browse")
        for col, text, w in (("region", "Country / region", 200), ("place", "Place", 200),
                             ("found", "Found as", 380)):
            self.tree.heading(col, text=tr(text))
            self.tree.column(col, width=w, anchor="w")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        ef = ttk.Frame(self)
        ef.pack(fill="x", **pad)
        self.e_region = tk.StringVar()
        self.e_place = tk.StringVar()
        ttk.Label(ef, text=tr("Country / region")).pack(side="left", padx=4)
        r_entry = ttk.Entry(ef, textvariable=self.e_region, width=24)
        r_entry.pack(side="left", padx=4)
        ttk.Label(ef, text=tr("Place")).pack(side="left", padx=4)
        p_entry = ttk.Entry(ef, textvariable=self.e_place, width=24)
        p_entry.pack(side="left", padx=4)
        p_entry.bind("<Return>", lambda e: self.add())
        ttk.Button(ef, text=tr("Add"), command=self.add).pack(side="left", padx=8)
        ttk.Button(ef, text=tr("Edit"), command=self.edit).pack(side="left", padx=2)
        ttk.Button(ef, text=tr("Remove"), command=self.remove).pack(side="left", padx=2)

        bf = ttk.Frame(self)
        bf.pack(fill="x", **pad)
        self.status = ttk.Label(bf, text="")
        self.status.pack(side="left")
        ttk.Button(bf, text=tr("Close"), command=self.destroy).pack(side="right", padx=4)
        self.btn_save = ttk.Button(bf, text=tr("Save and show"), command=self.save)
        self.btn_save.pack(side="right", padx=4)

        self.fill()
        r_entry.focus_set()

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for p in self.places:
            found = p.get("found") or ("" if p.get("lat") is not None else "not searched yet")
            self.tree.insert("", "end", values=(p["region"], p["place"], tr(found)))

    def add(self):
        if self.busy or not self.e_place.get().strip():
            return
        self.places.append(new_entry(self.e_region.get(), self.e_place.get()))
        self.e_region.set("")
        self.e_place.set("")
        self.fill()

    def _selected(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None

    def edit(self):
        i = self._selected()
        if self.busy or i is None:
            return
        p = self.places.pop(i)
        self.e_region.set(p["region"])
        self.e_place.set(p["place"])
        self.fill()

    def remove(self):
        i = self._selected()
        if self.busy or i is None:
            return
        self.places.pop(i)
        self.fill()

    def save(self):
        if self.busy:
            return
        hr, hp = self.home_region.get().strip(), self.home_place.get().strip()
        old = self.home or {}
        if hp and not (old.get("place") == hp and old.get("region") == hr and old.get("lat") is not None):
            self.home = new_entry(hr, hp)
        elif not hp:
            self.home = None
        self.busy = True
        self.btn_save.state(["disabled"])
        self.status.config(text=tr("Searching places …"))
        threading.Thread(target=self._work, daemon=True).start()
        self.after(150, self._poll)

    def _resolve(self, entry):
        if entry.get("lat") is not None:
            return
        try:
            res = geocode.lookup(entry["region"], entry["place"])
        except Exception:
            entry["found"] = ERR_NETWORK
            return
        if res:
            entry.update(res)
        else:
            entry["found"] = ERR_NOT_FOUND
        time.sleep(0.25)

    def _work(self):
        todo = ([self.home] if self.home else []) + self.places
        for n, e in enumerate(todo, 1):
            self.q.put(("msg", tr("Searching {n}/{total}: {place}",
                                  n=n, total=len(todo), place=e["place"])))
            self._resolve(e)
        try:
            os.makedirs(backdrop.APP_DIR, exist_ok=True)
            with open(TRAVEL_FILE, "w", encoding="utf-8") as f:
                json.dump({"home": self.home, "places": self.places}, f, ensure_ascii=False, indent=1)
        except Exception as e:
            self.q.put(("msg", tr("Saving failed: {err}", err=repr(e))))
        self.q.put(("done", sum(1 for e in todo if e.get("lat") is None)))

    def _poll(self):
        try:
            if not self.winfo_exists():
                return
            while True:
                kind, val = self.q.get_nowait()
                if kind == "msg":
                    self.status.config(text=val)
                else:
                    self.busy = False
                    self.btn_save.state(["!disabled"])
                    self.fill()
                    self.home_info.config(text=tr((self.home or {}).get("found", "")))
                    self.status.config(text=tr("Saved.") if val == 0 else
                                       tr("Saved - {n} place(s) not found.", n=val))
                    if self.on_saved:
                        self.on_saved()
                    return
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.after(150, self._poll)
