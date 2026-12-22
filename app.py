import ctypes
import os
import queue
import sys
import tkinter as tk
import sgp4
import truststore

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import pystray
from PIL import Image, ImageDraw

import autostart
import backdrop
import i18n
from click_watcher import ClickWatcher
from engine import Engine
from i18n import tr
from news_window import NewsWindow
from setup_dialog import SetupDialog
from travel_window import TravelWindow
from catastrophy_window import CatastrophyWindow
from satellite_window import SatelliteWindow

if sys.stdout is None or sys.stderr is None:      # pythonw: no console window
    os.makedirs(backdrop.APP_DIR, exist_ok=True)
    _log = open(os.path.join(backdrop.APP_DIR, "backdrop.log"), "a",
                buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = _log

MUTEX_NAME = "Local\\WorldBackdropSingleInstance"
ERROR_ALREADY_EXISTS = 183


def acquire_single_instance():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = k32.CreateMutexW(None, False, MUTEX_NAME)
    return handle, ctypes.get_last_error() == ERROR_ALREADY_EXISTS


def resource_path(name):
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


def make_icon(size=64):
    """Tray icon: the rendered globe (worldbackdrop.png), with a drawn fallback."""
    try:
        img = Image.open(resource_path("worldbackdrop.png")).convert("RGBA")
        return img.resize((size, size), Image.Resampling.LANCZOS)
    except Exception:
        return _fallback_icon(size)


def _fallback_icon(size=64):
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([8, 8, S - 8, S - 8], fill=(70, 130, 220, 255))
    d.ellipse([22, 22, S - 22, S - 22], fill=(14, 38, 78, 255))
    land = (62, 140, 100, 255)
    d.polygon([(105, 60), (150, 68), (142, 108), (118, 100)], fill=land)
    d.polygon([(112, 120), (152, 126), (160, 170), (132, 200), (110, 160)], fill=land)
    d.polygon([(58, 92), (90, 80), (95, 122), (70, 132)], fill=land)
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shade).pieslice([22, 22, S - 22, S - 22], -90, 90,
                                   fill=(0, 3, 14, 150))
    img = Image.alpha_composite(img, shade)
    return img.resize((size, size), Image.Resampling.LANCZOS)


class App:
    def __init__(self, show_dialog=False):
        self.engine = Engine()
        i18n.set_language(self.engine.cfg["global"].get("language", "auto"))
        self.root = tk.Tk()
        self.root.withdraw()
        self.q = queue.Queue()
        self.dialog = None
        self.news = None
        self.crisis = None
        self.sats = None
        self.travel = None
        self.watcher = None
        self.running = True
        self.ticks = 0
        self.show_dialog = show_dialog
        self.icon = pystray.Icon("worldbackdrop", make_icon(), "World Backdrop",
                                 self._menu())

    def _menu(self):
        put = self.q.put
        return pystray.Menu(
            pystray.MenuItem(lambda it: tr("Settings…"), lambda i, it: put("settings"),
                             default=True),
            pystray.MenuItem(lambda it: tr("Refresh now"), lambda i, it: put("refresh")),
            pystray.MenuItem(
                lambda it: tr("Resume") if self.engine.user_paused else tr("Pause"),
                lambda i, it: put("pause")),
            pystray.MenuItem(lambda it: tr("Travel destinations…"), lambda i, it: put("travel")),
            pystray.MenuItem(lambda it: tr("News…"), lambda i, it: put("news")),
            pystray.MenuItem(lambda it: tr("Crisis areas…"), lambda i, it: put("catastrophy")),
            pystray.MenuItem(lambda it: tr("Swap front/back view"), lambda i, it: put("swap")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda it: tr("Quit"), lambda i, it: put("quit")),
        )

    def handle(self, cmd):
        arg = None
        if isinstance(cmd, tuple):
            cmd, arg = cmd
        if cmd == "settings":
            self.open_dialog()
        elif cmd == "refresh":
            self.engine.request_refresh()
        elif cmd == "swap":
            self.engine.toggle_swap()
        elif cmd == "travel":
            self.open_travel()
        elif cmd == "pause":
            self.engine.user_paused = not self.engine.user_paused
            self.engine.wake.set()
            self.icon.update_menu()
        elif cmd == "lang":
            self.icon.update_menu()
        elif cmd == "news":
            self.open_news(arg)
        elif cmd == "catastrophy":
            self.open_catastrophy(arg)
        elif cmd == "satellites":
            self.open_satellites(arg)
        elif cmd == "quit":
            self.quit()

    def open_travel(self):
        if self.travel is not None and self.travel.winfo_exists():
            self.travel.deiconify()
            self.travel.lift()
            self.travel.focus_force()
            return
        self.travel = TravelWindow(self.root, on_saved=self.engine.request_refresh)

    def _news_module(self):
        return next((m for m in self.engine.modules
                     if m.name == "news" and m.enabled), None)

    def resolve_click(self, x, y):
        for m in self.engine.modules:
            if not m.enabled or not hasattr(m, "hit"):
                continue
            if not m.settings.get("click_open", True):
                continue
            iid = m.hit(x, y)
            if iid is not None:
                return (m.name, iid)
        return None

    def _check_icons(self):
        m = self._news_module()
        return True if m is None else bool(m.settings.get("check_icons", True))

    @staticmethod
    def _bring_to_front(win):
        win.lift()
        win.attributes("-topmost", True)
        win.after(400, lambda: win.attributes("-topmost", False))
        win.focus_force()

    def open_news(self, item_id=None):
        if self.news is not None and self.news.winfo_exists():
            self.news.deiconify()
            self.news.reload(item_id)
            win = self.news
        else:
            win = self.news = NewsWindow(self.root, item_id)
        self._bring_to_front(win)

    def open_satellites(self, sat_id=None):
        if self.sats is not None and self.sats.winfo_exists():
            self.sats.deiconify()
            self.sats.reload(sat_id)
            win = self.sats
        else:
            win = self.sats = SatelliteWindow(self.root, sat_id)
        self._bring_to_front(win)

    def open_catastrophy(self, event_id=None):
        if self.crisis is not None and self.crisis.winfo_exists():
            self.crisis.deiconify()
            self.crisis.reload(event_id)
            win = self.crisis
        else:
            win = self.crisis = CatastrophyWindow(self.root, event_id)
        self._bring_to_front(win)

    def open_dialog(self):
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.deiconify()
            self.dialog.lift()
            self.dialog.focus_force()
            return
        self.dialog = SetupDialog(self.root, self.engine, on_quit=self.quit,
                                  on_language=lambda: self.q.put("lang"))

    def poll(self):
        if not self.running:
            return
        try:
            while True:
                self.handle(self.q.get_nowait())
        except queue.Empty:
            pass
        self.ticks += 1
        if self.ticks % 25 == 0:
            st = self.engine.status()
            txt = "World Backdrop"
            if st["paused"]:
                txt += " – " + tr("paused ({reason})", reason=tr(st["paused"]))
            self.icon.title = txt[:120]
        self.root.after(200, self.poll)

    def quit(self):
        if not self.running:
            return
        self.running = False
        self.engine.stop()
        if self.watcher:
            self.watcher.stop()
        try:
            self.icon.stop()
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        try:
            autostart.refresh()
        except Exception as e:
            print("autostart refresh failed:", e)
        self.engine.start()
        self.icon.run_detached()

        self.watcher = ClickWatcher(self.resolve_click, self.q.put,
                                    check_icons=self._check_icons)

        self.watcher.start()

        if self.show_dialog:
            self.q.put("settings")
        self.root.after(200, self.poll)
        self.root.mainloop()


def main():
    handle, exists = acquire_single_instance()
    if exists:
        print("World Backdrop is already running.")
        return
    App(show_dialog="--show" in sys.argv).run()


if __name__ == "__main__":
    main()
