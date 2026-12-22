import time
import numpy as np
from PIL import ImageDraw, ImageFont
from typing import Any


class Module:
    name = "base"            # unique key (settings.json)
    title = "Base"           # display name in the setup dialog (translated via i18n.tr)
    order = 50               # drawing order: small = bottom
    default_settings = {"enabled": True, "interval_min": 10}
    # used by the setup dialog; labels are English source strings (translated via i18n.tr)
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min)", "type": "int",
         "min": 1, "max": 1440},
    ]
    retry_after_error_s = 60
    reserve_priority = 100   # label priority: modules with smaller values claim label space first

    def __init__(self, settings=None):
        self.settings = {**self.default_settings, **(settings or {})}
        self.data: Any = None
        self.last_fetch = 0.0
        self.error = None

    # --- to be overridden by the module ---
    def fetch(self):
        """Fetch/compute data (may block; runs outside the GUI thread)."""
        return None

    def settings_changed(self, old, new):
        """True = data must be fetched again. Purely visual settings: False."""
        return True

    def draw(self, cv, view):
        """Draw onto the canvas. self.data holds the result of the last fetch()."""

    def reserve(self, cv, view):
        """Optional pre-pass: claim label space with cv.reserve(box) before any module draws."""

    # --- scheduler helpers ---
    @property
    def enabled(self):
        return bool(self.settings.get("enabled", True))

    def due(self, now=None, factor=1.0):
        now = now or time.time()
        wait = (self.retry_after_error_s if self.error
                else self.settings.get("interval_min", 10) * 60 * factor)
        return self.enabled and (now - self.last_fetch) >= wait

    def refresh(self, now=None):
        """True if the data changed (a redraw is needed)."""
        self.last_fetch = now or time.time()
        try:
            self.data = self.fetch()
            self.error = None
            return True
        except Exception as e:
            self.error = e
            print(f"[{self.name}] fetch error: {e!r} (keeping previous data)")
            return False


# ---------- Drawing helpers ----------
def visible_runs(z):
    """Returns (start, end) index pairs of contiguous front-side points."""
    m = (np.asarray(z) > 0).astype(int)
    d = np.diff(np.r_[0, m, 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def get_font(px):
    for name in ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, int(px))
        except OSError:
            pass
    return ImageFont.load_default()


def overlay(cv):
    """Transparent layer + draw object; afterwards call cv.composite(layer)."""
    layer = cv.new_layer()
    return layer, ImageDraw.Draw(layer)
