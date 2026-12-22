import importlib.util, inspect, json, os, sys, threading, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backdrop
import power
from module_api import Module

BASE_DIR = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))   # _MEIPASS: unpacked EXE
MODULE_DIR = os.path.join(BASE_DIR, "modules")
SETTINGS_FILE = os.path.join(backdrop.APP_DIR, "settings.json")

DEFAULT_GLOBAL = {
    "tick_seconds": 15,
    "min_render_gap_s": 30,
    "set_wallpaper": True,
    "master_interval_min": 0,        # 0 = off (individual intervals), >0 = all modules in lockstep
    "center_mode": "timezone",       # timezone | greenwich | manual
    "center_lon_manual": 0.0,
    "tz_offset_h": None,             # None = system time zone (without daylight saving)
    "tilt_deg": 0.0,                 # tilt angle = latitude at the image center
    "idle_pause_min": "auto",        # "auto" = screensaver timeout, number = minutes, 0 = off
    "pause_on_screensaver": True,
    "pause_on_lock": True,
    "monitor_mode": "1",             # "1" or "2"
    "swap_monitors": False,          # swap front/back view
    "battery_mode": "slower",        # normal | slower | pause
    "battery_factor": 3.0,
    "language": "auto",              # auto | de | en
}


def discover_modules():
    classes = []
    if not os.path.isdir(MODULE_DIR):
        return classes
    for fn in sorted(os.listdir(MODULE_DIR)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        path = os.path.join(MODULE_DIR, fn)
        try:
            spec = importlib.util.spec_from_file_location(f"bd_mod_{fn[:-3]}", path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            cls = getattr(mod, "MODULE", None)
            if cls is None:
                cls = next((c for _, c in inspect.getmembers(mod, inspect.isclass)
                            if issubclass(c, Module) and c is not Module
                            and c.__module__ == mod.__name__), None)
            if cls:
                classes.append(cls)
        except Exception:
            print(f"Module {fn} could not be loaded:")
            traceback.print_exc()
    return classes


class Engine:
    def __init__(self):
        os.makedirs(backdrop.APP_DIR, exist_ok=True)
        self.classes = discover_modules()
        self.cfg = {"global": dict(DEFAULT_GLOBAL), "modules": {}}
        self.modules = []
        self.land = None
        self.last_render = 0.0
        self.last_master = 0.0
        self.flip = 0
        self.settings_mtime = 0.0
        self.dirty = True
        self.paused_reason = ""
        self.user_paused = False
        self.force_flag = False
        self.stop_ev = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.load_settings()

    # ---------- Settings ----------
    def load_settings(self):
        saved = {}
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
            except Exception as e:
                print("settings.json is invalid, using defaults:", e)
        self.cfg["global"] = {**DEFAULT_GLOBAL, **saved.get("global", {})}
        old = {m.name: m for m in self.modules}
        self.modules = []
        for cls in self.classes:
            s = saved.get("modules", {}).get(cls.name, {})
            new = {**cls.default_settings, **s}
            m = old.get(cls.name)
            if m is None:
                m = cls(s)
            elif m.settings != new:
                if m.settings_changed(m.settings, new):
                    m.last_fetch = 0.0      # change affects the data -> fetch again right away
                    m.error = None
            m.settings = new
            self.modules.append(m)
        self.cfg["modules"] = {m.name: m.settings for m in self.modules}
        self._write_settings(self.cfg)
        self.dirty = True       # global change (e.g. view) -> redraw only

    def _write_settings(self, cfg):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        self.settings_mtime = os.path.getmtime(SETTINGS_FILE)

    def update_settings(self, cfg):
        """For the setup dialog: writes the file; the worker reloads it on the next tick."""
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        self.wake.set()

    def _check_settings_changed(self):
        try:
            if os.path.getmtime(SETTINGS_FILE) != self.settings_mtime:
                print("settings.json changed, reloading")
                self.load_settings()
        except OSError:
            pass

    # ---------- View ----------
    def make_view(self):
        g = self.cfg["global"]
        mode = g["center_mode"]
        if mode == "greenwich":
            lon = 0.0
        elif mode == "manual":
            lon = float(g["center_lon_manual"])
        else:
            off = g["tz_offset_h"]
            if off is None:
                off = -time.timezone / 3600.0     # standard time, without daylight saving
            lon = float(off) * 15.0
        lon = (lon + 180) % 360 - 180
        tilt = max(-80.0, min(80.0, float(g["tilt_deg"])))
        return backdrop.View(lon0=lon, lat0=tilt)

    def make_views(self, n):
        front = self.make_view()
        back = backdrop.View(lon0=(front.lon0 + 360) % 360 - 180, lat0=-front.lat0)
        swap = bool(self.cfg["global"].get("swap_monitors", False))
        a, b = (back, front) if swap else (front, back)
        return [a] if n == 1 else [a, b]

    def monitor_layout(self):
        rects = backdrop.get_monitor_rects()
        if not rects:
            w, h = backdrop.get_primary_resolution()
            return [(0, 0, w, h)]
        if str(self.cfg["global"].get("monitor_mode", "1")) == "2" and len(rects) >= 2:
            return rects[:2]
        return rects[:1]

    def toggle_swap(self):
        g = self.cfg["global"]
        g["swap_monitors"] = not g.get("swap_monitors", False)
        self.update_settings(self.cfg)
        self.force_flag = True
        self.wake.set()

    def _idle_limit_s(self):
        v = self.cfg["global"].get("idle_pause_min", "auto")
        if v in (0, "0", None, False):
            return 0
        if v == "auto":
            t = power.screensaver_timeout_s()
            return t if t > 0 else 600      # without a screensaver: 10 minutes
        return float(v) * 60

    # ---------- Pause / battery ----------
    # The returned reasons are English source strings; the UI translates them with tr().
    def _pause_reason(self):
        if self.user_paused:
            return "Paused manually"
        g = self.cfg["global"]
        lim = self._idle_limit_s()
        if lim and power.idle_seconds() >= lim:
            return "Idle (no input)"
        if g["pause_on_screensaver"] and power.screensaver_running():
            return "Screensaver"
        if g["pause_on_lock"] and power.session_locked():
            return "Session locked"
        if g["battery_mode"] == "pause" and power.on_battery():
            return "On battery"
        return ""

    def _battery_factor(self):
        g = self.cfg["global"]
        if g["battery_mode"] == "slower" and power.on_battery():
            return max(1.0, float(g["battery_factor"]))
        return 1.0

    # ---------- Main loop ----------
    def tick(self, force=False):
        self._check_settings_changed()
        g = self.cfg["global"]
        now = time.time()

        reason = "" if force else self._pause_reason()
        if reason:
            if reason != self.paused_reason:
                print(f"Paused: {reason}")
            self.paused_reason = reason
            return
        if self.paused_reason:
            print("Resumed")
            self.paused_reason = ""
            self.dirty = True

        factor = self._battery_factor()
        master = float(g["master_interval_min"]) * 60 * factor
        master_due = master > 0 and (now - self.last_master) >= master
        if force or master_due:
            self.last_master = now

        for m in self.modules:
            if not m.enabled:
                continue
            if force or master_due or m.last_fetch == 0:
                need = True
            elif master > 0:
                need = False
            else:
                need = m.due(now, factor)
            if need and m.refresh(now):
                self.dirty = True

        if self.dirty and (force or (now - self.last_render) >= g["min_render_gap_s"]):
            self.render_and_apply()

    def render_and_apply(self):
        t0 = time.time()
        if self.land is None:
            self.land = backdrop.load_land()
        active = [m for m in self.modules if m.enabled]
        rects = self.monitor_layout()
        views = self.make_views(len(rects))
        imgs = [backdrop.render(view=v, land=self.land,
                                size=(r[2] - r[0], r[3] - r[1]),
                                modules=active, mon_idx=i, rect=r)
                for i, (v, r) in enumerate(zip(views, rects))]
        img = imgs[0] if len(imgs) == 1 else backdrop.compose_span(imgs, rects)
        self.flip ^= 1
        path = os.path.join(backdrop.APP_DIR, f"backdrop_{self.flip}.png")
        img.save(path)
        if self.cfg["global"]["set_wallpaper"]:
            backdrop.set_wallpaper(path, span=len(imgs) > 1)
        self.last_render = time.time()
        self.dirty = False
        print(f"Render {self.last_render - t0:.1f}s ({len(imgs)} monitor(s)) -> {path}")

    # ---------- Thread control ----------
    def run(self):
        self.force_flag = True
        while not self.stop_ev.is_set():
            force, self.force_flag = self.force_flag, False
            try:
                self.tick(force=force)
            except Exception:
                traceback.print_exc()
            self.wake.wait(self.cfg["global"]["tick_seconds"])
            self.wake.clear()

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True, name="engine")
        self.thread.start()

    def stop(self):
        self.stop_ev.set()
        self.wake.set()

    def request_refresh(self):
        self.force_flag = True
        self.wake.set()

    def status(self):
        return {
            "paused": self.paused_reason,
            "last_render": self.last_render,
            "modules": [{"name": m.name, "title": m.title, "enabled": m.enabled,
                         "last_fetch": m.last_fetch,
                         "error": repr(m.error) if m.error else ""} for m in self.modules],
        }


if __name__ == "__main__":
    eng = Engine()
    if "--once" in sys.argv:
        eng.tick(force=True)
    else:
        try:
            eng.run()
        except KeyboardInterrupt:
            print("Stopped.")
