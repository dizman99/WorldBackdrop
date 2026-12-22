import numpy as np
from module_api import Module, visible_runs, get_font, overlay

LONDON = (-0.1276, 51.5072)


class GridModule(Module):
    name = "grid"
    title = "Grid + London"
    order = 10
    default_settings = {"enabled": True, "interval_min": 60,
                        "step_deg": 30, "show_london": True}
    settings_schema = Module.settings_schema + [
        {"key": "step_deg", "label": "Grid spacing (degrees)", "type": "int",
         "min": 10, "max": 90},
        {"key": "show_london", "label": "Mark London", "type": "bool"},
    ]

    def draw(self, cv, view):
        layer, d = overlay(cv)
        step = int(self.settings["step_deg"])
        w = max(1, int(cv.scale * 1.2))
        col = (140, 180, 230, 70)
        lats = np.linspace(-90, 90, 91)
        lons = np.linspace(-180, 180, 181)
        for lon in range(-180, 180, step):
            self._line(cv, view, d, np.full_like(lats, lon), lats, col, w)
        for lat in range(-90 + step, 90, step):
            self._line(cv, view, d, lons, np.full_like(lons, lat), col, w)
        if self.settings["show_london"]:
            x, y, z = view.project(*LONDON)
            if z > 0:
                X, Y = cv.px(x, y)
                r = 5 * cv.scale
                d.ellipse([X - r, Y - r, X + r, Y + r], fill=(255, 200, 60, 255))
                d.text((X + 10 * cv.scale, Y - 10 * cv.scale), "London",
                       font=get_font(18 * cv.scale), fill=(255, 235, 170, 255))
        cv.composite(layer)

    @staticmethod
    def _line(cv, view, d, lon, lat, col, w):
        x, y, z = view.project(lon, lat)
        for a, b in visible_runs(z):
            if b - a >= 2:
                d.line(cv.points(x[a:b], y[a:b]), fill=col, width=w)


MODULE = GridModule
