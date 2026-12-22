import copy
import time
import tkinter as tk
from tkinter import ttk, messagebox

import autostart
from i18n import set_language, tr

# Source strings are English; i18n.tr() translates them for display.
GLOBAL_GROUPS = [
    ("View", [
        {"key": "center_mode", "label": "Center on", "type": "choice",
         "choices": [("timezone", "System time zone"),
                     ("greenwich", "Greenwich (0°)"),
                     ("manual", "Manual longitude")]},
        {"key": "center_lon_manual", "label": "Manual longitude (° E)",
         "type": "float", "min": -180, "max": 180},
        {"key": "monitor_mode", "label": "Monitors", "type": "choice",
         "choices": [("1", "1 monitor"), ("2", "2 monitors (front and back)")]},
        {"key": "swap_monitors", "label": "Swap view (front/back)", "type": "bool"},
        {"key": "tz_offset_h", "label": "Override time zone (UTC±h, empty = system)",
         "type": "optfloat", "min": -12, "max": 14},
        {"key": "tilt_deg", "label": "Tilt angle (°)",
         "type": "float", "min": -80, "max": 80},
    ]),
    ("Timer", [
        {"key": "master_interval_min", "label": "Master interval (min, 0 = off)",
         "type": "float", "min": 0, "max": 1440},
        {"key": "min_render_gap_s", "label": "Minimum time between renders (s)",
         "type": "int", "min": 5, "max": 3600},
        {"key": "tick_seconds", "label": "Check interval (s)",
         "type": "int", "min": 2, "max": 300},
        {"key": "set_wallpaper", "label": "Actually set wallpaper",
         "type": "bool"},
    ]),
    ("Energy", [
        {"key": "idle_pause_min", "label": "Pause when idle (min, auto, 0 = off)",
         "type": "autonum", "min": 0, "max": 1440},
        {"key": "pause_on_screensaver", "label": "Pause on screensaver",
         "type": "bool"},
        {"key": "pause_on_lock", "label": "Pause when session is locked",
         "type": "bool"},
        {"key": "battery_mode", "label": "When running on battery", "type": "choice",
         "choices": [("normal", "Keep running normally"),
                     ("slower", "Lengthen intervals"),
                     ("pause", "Pause")]},
        {"key": "battery_factor", "label": "Battery slowdown factor",
         "type": "float", "min": 1, "max": 20},
    ]),
    ("Startup", [
        {"key": "autostart", "label": "Start with Windows", "type": "bool"},
    ]),
    ("Language", [
        {"key": "language", "label": "Language / Sprache", "type": "choice",
         "choices": [("auto", "Automatic (system)"), ("de", "Deutsch"), ("en", "English")]},
    ]),
]


def fmt_time(ts):
    return "–" if not ts else time.strftime("%H:%M:%S", time.localtime(ts))


class Field:
    def __init__(self, parent, spec, value):
        self.spec = spec
        t = spec["type"]
        self.var: tk.Variable
        if t == "bool":
            self.var = tk.BooleanVar(value=bool(value))
            self.w = ttk.Checkbutton(parent, variable=self.var)
        elif t == "choice":
            self.map = {k: tr(v) for k, v in spec["choices"]}
            self.rev = {v: k for k, v in self.map.items()}
            self.var = tk.StringVar(value=self.map.get(value, str(value)))
            self.w = ttk.Combobox(parent, textvariable=self.var, state="readonly",
                                  values=list(self.map.values()), width=26)
        elif t == "multichoice":
            self.labels = {k: lab for _, items in spec["groups"] for k, lab in items}
            self.sel = [k for k in (value if isinstance(value, list) else [])
                        if k in self.labels]
            self.var = tk.StringVar()
            self.w = ttk.Frame(parent)
            ttk.Label(self.w, textvariable=self.var, width=18).pack(side="left")
            ttk.Button(self.w, text=tr("Choose…"), command=self._choose).pack(side="left")
            self._summary()
        else:
            text = "" if value is None else str(value)
            self.var = tk.StringVar(value=text)
            self.w = ttk.Entry(parent, textvariable=self.var,
                               width=44 if t == "text" else 28)

    def _summary(self):
        self.var.set(tr("{n} selected", n=len(self.sel)))

    def _choose(self):
        MultiPicker(self.w.winfo_toplevel(), self.spec, self.sel, self._picked)

    def _picked(self, keys):
        self.sel = keys
        self._summary()

    def get(self):
        sp, t = self.spec, self.spec["type"]
        if t == "bool":
            return bool(self.var.get())
        if t == "choice":
            return self.rev[self.var.get()]
        if t == "multichoice":
            return list(self.sel)
        if t == "text":
            return self.var.get().strip()
        s = self.var.get().strip().replace(",", ".")
        try:
            if t == "optfloat":
                if s == "":
                    return None
                v = float(s)
            elif t == "autonum":
                if s.lower() == "auto":
                    return "auto"
                v = float(s)
            elif t == "int":
                v = int(float(s))
            else:
                v = float(s)
        except ValueError:
            raise ValueError(tr('"{label}": invalid number "{s}"',
                                label=tr(sp["label"]), s=s))
        lo, hi = sp.get("min"), sp.get("max")
        if lo is not None:
            v = max(lo, v)
        if hi is not None:
            v = min(hi, v)
        return int(v) if t == "int" else v

class MultiPicker(tk.Toplevel):
    """Checklist dialog for fields of type "multichoice"."""

    def __init__(self, master, spec, selected, on_ok):
        super().__init__(master)
        self.on_ok = on_ok
        self.vars = {}
        self.title(tr(spec["label"]))
        self.geometry("480x620")
        self.minsize(380, 360)
        self.transient(master)

        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=(8, 0))
        for label, keys in spec.get("presets", []):
            ttk.Button(top, text=tr(label),
                       command=lambda k=keys: self._set(k)).pack(side="left", padx=(0, 4))

        body = ScrollFrame(self)
        body.pack(fill="both", expand=True, padx=8, pady=6)
        for title, items in spec["groups"]:
            lf = ttk.LabelFrame(body.inner, text=tr(title), padding=6)
            lf.pack(fill="x", padx=4, pady=4)
            lf.columnconfigure(0, weight=1)
            lf.columnconfigure(1, weight=1)
            for i, (key, label) in enumerate(items):
                v = tk.BooleanVar(value=key in selected)
                self.vars[key] = v
                ttk.Checkbutton(lf, text=tr(label), variable=v).grid(
                    row=i // 2, column=i % 2, sticky="w", padx=6, pady=1)

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text=tr("OK"), command=self._ok).pack(side="right")
        ttk.Button(bar, text=tr("Cancel"), command=self.destroy).pack(side="right", padx=6)
        self.wait_visibility()
        self.grab_set()

    def _set(self, keys):
        for k, v in self.vars.items():
            v.set(k in keys)

    def _ok(self):
        self.on_ok([k for k, v in self.vars.items() if v.get()])
        self.destroy()

class ScrollFrame(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")


class SetupDialog(tk.Toplevel):

    def __init__(self, master, engine, on_quit=None, on_language=None):
        super().__init__(master)
        self.master_root = master
        self.engine = engine
        self.on_quit = on_quit
        self.on_language = on_language
        self._after = None
        self._applied_lang = engine.cfg["global"].get("language", "auto")
        self.title(tr("World Backdrop – Settings"))
        self.geometry("680x640")
        self.minsize(560, 480)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        tab_g = ScrollFrame(nb)
        tab_m = ScrollFrame(nb)
        tab_s = ttk.Frame(nb)
        nb.add(tab_g, text=tr("General"))
        nb.add(tab_m, text=tr("Modules"))
        nb.add(tab_s, text=tr("Status"))

        self.gfields = {}
        g = engine.cfg["global"]
        for title, specs in GLOBAL_GROUPS:
            lf = ttk.LabelFrame(tab_g.inner, text=tr(title), padding=8)
            lf.pack(fill="x", padx=8, pady=6)
            for r, spec in enumerate(specs):
                if spec["key"] == "autostart":
                    value = autostart.is_enabled()          # the registry is the source of truth
                else:
                    value = g.get(spec["key"], "auto" if spec["key"] == "language" else None)
                f = Field(lf, spec, value)
                ttk.Label(lf, text=tr(spec["label"])).grid(row=r, column=0, sticky="w",
                                                           padx=(0, 12), pady=2)
                f.w.grid(row=r, column=1, sticky="w", pady=2)
                self.gfields[spec["key"]] = f

        self.mfields = {}
        for m in engine.modules:
            lf = ttk.LabelFrame(tab_m.inner, text=tr(m.title), padding=8)
            lf.pack(fill="x", padx=8, pady=6)
            fields = {}
            for r, spec in enumerate(m.settings_schema):
                f = Field(lf, spec, m.settings.get(spec["key"]))
                ttk.Label(lf, text=tr(spec["label"])).grid(row=r, column=0, sticky="w",
                                                           padx=(0, 12), pady=2)
                f.w.grid(row=r, column=1, sticky="w", pady=2)
                fields[spec["key"]] = f
            self.mfields[m.name] = fields

        self.lbl_state = ttk.Label(tab_s, text="")
        self.lbl_state.pack(anchor="w", padx=10, pady=(10, 0))
        self.lbl_render = ttk.Label(tab_s, text="")
        self.lbl_render.pack(anchor="w", padx=10)
        self.lbl_view = ttk.Label(tab_s, text="")
        self.lbl_view.pack(anchor="w", padx=10, pady=(0, 8))
        cols = ("module", "active", "fetch", "error")
        self.tree = ttk.Treeview(tab_s, columns=cols, show="headings", height=10)
        for c, t, w in (("module", "Module", 180), ("active", "Active", 60),
                        ("fetch", "Last fetch", 110), ("error", "Error", 260)):
            self.tree.heading(c, text=tr(t))
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text=tr("Apply"), command=self.apply).pack(side="left")
        ttk.Button(bar, text=tr("Apply + refresh now"),
                   command=lambda: self.apply(refresh=True)).pack(side="left", padx=6)
        ttk.Button(bar, text=tr("Quit"), command=self.quit_app).pack(side="right")

        self._poll()

    def apply(self, refresh=False):
        try:
            cfg = copy.deepcopy(self.engine.cfg)
            for k, f in self.gfields.items():
                cfg["global"][k] = f.get()
            for name, fields in self.mfields.items():
                ms = cfg["modules"].setdefault(name, {})
                for k, f in fields.items():
                    ms[k] = f.get()
        except ValueError as e:
            messagebox.showerror(tr("Invalid input"), str(e), parent=self)
            return False
        want_autostart = bool(cfg["global"].pop("autostart", False))
        try:
            if want_autostart != autostart.is_enabled():
                autostart.set_enabled(want_autostart)
        except OSError as e:
            messagebox.showerror(tr("Error"),
                                 tr("Could not change the startup setting: {err}", err=e),
                                 parent=self)
        self.engine.update_settings(cfg)
        new_lang = cfg["global"].get("language", "auto")
        set_language(new_lang)
        if self.on_language:
            self.on_language()
        if new_lang != self._applied_lang:
            self._applied_lang = new_lang
            messagebox.showinfo(tr("Restart required"),
                                tr("The language change takes effect after restarting World Backdrop."),
                                parent=self)
        if refresh:
            self.engine.request_refresh()
        return True

    def _poll(self):
        st = self.engine.status()
        state = (tr("paused ({reason})", reason=tr(st["paused"])) if st["paused"]
                 else tr("active"))
        self.lbl_state.config(text=tr("Status: {state}", state=state))
        self.lbl_render.config(text=tr("Last render: {time}", time=fmt_time(st["last_render"])))
        try:
            v = self.engine.make_view()
            self.lbl_view.config(text=tr("View center: {lon:.1f}° longitude, tilt {lat:.1f}°",
                                         lon=v.lon0, lat=v.lat0))
        except Exception:
            pass
        for m in st["modules"]:
            vals = (tr(m["title"]), tr("yes") if m["enabled"] else tr("no"),
                    fmt_time(m["last_fetch"]), m["error"])
            if self.tree.exists(m["name"]):
                self.tree.item(m["name"], values=vals)
            else:
                self.tree.insert("", "end", iid=m["name"], values=vals)
        self._after = self.after(2000, self._poll)

    def destroy(self):
        if self._after is not None:
            try:
                self.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        super().destroy()

    def quit_app(self):
        if self.on_quit:
            self.on_quit()
        else:
            self.engine.stop()
            self.master_root.destroy()
