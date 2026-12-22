import json
import math
import os

import numpy as np

import backdrop
from module_api import Module, get_font, overlay, visible_runs

TRAVEL_FILE = os.path.join(backdrop.APP_DIR, "travel_places.json")
COL_LINE = (255, 176, 96)
COL_DOT = (255, 226, 150)


def _vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])


def _ll(v):
    v = v / np.linalg.norm(v)
    return (math.degrees(math.asin(max(-1.0, min(1.0, float(v[2]))))),
            math.degrees(math.atan2(float(v[1]), float(v[0]))))


def gc_points(a, b, step_deg=1.0):
    va, vb = _vec(*a), _vec(*b)
    ang = math.acos(max(-1.0, min(1.0, float(va @ vb))))
    s = math.sin(ang)
    if s < 1e-6:
        return [a, b]
    n = max(2, int(math.degrees(ang) / step_deg) + 1)
    return [_ll((math.sin((1 - i / n) * ang) * va + math.sin(i / n * ang) * vb) / s)
            for i in range(n + 1)]


def _overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


class TravelModule(Module):
    name = "travel"
    title = "Travel"
    order = 22
    default_settings = {
        "enabled": True,
        "interval_min": 5,
        "line_width": 1.4,
        "opacity": 60,
        "dot_size": 3.0,
        "show_labels": False,
        "show_home": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "line_width", "label": "Line width", "type": "float", "min": 0.5, "max": 4.0},
        {"key": "opacity", "label": "Line opacity (%)", "type": "int", "min": 10, "max": 100},
        {"key": "dot_size", "label": "Dot size", "type": "float", "min": 1.0, "max": 6.0},
        {"key": "show_labels", "label": "Show place names", "type": "bool"},
        {"key": "show_home", "label": "Mark home", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self._mtime = 0.0
        self._data = {}

    def _load(self):
        try:
            m = os.path.getmtime(TRAVEL_FILE)
        except OSError:
            return {}
        if m != self._mtime:
            try:
                with open(TRAVEL_FILE, encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception:
                self._data = {}
            self._mtime = m
        return self._data

    def fetch(self):
        return self._load() or {"home": None, "places": []}

    @staticmethod
    def _poly(cv, view, d, pts, col, w):
        lat = np.array([p[0] for p in pts])
        lon = np.array([p[1] for p in pts])
        x, y, z = view.project(lon, lat)
        for a, b in visible_runs(z):
            X, Y = cv.px(x[a:b], y[a:b])
            P = list(zip(X.tolist(), Y.tolist()))
            if len(P) >= 2:
                d.line(P, fill=col, width=w, joint="curve")

    def draw(self, cv, view):
        data = self._load()
        home = data.get("home")
        places = [p for p in data.get("places", []) if p.get("lat") is not None]
        has_home = bool(home) and home.get("lat") is not None
        if not places and not has_home:
            return
        st = self.settings
        layer, d = overlay(cv)
        alpha = int(float(st["opacity"]) / 100.0 * 255)
        w = max(1, int(round(float(st["line_width"]) * cv.scale)))
        if has_home:
            h = (home["lat"], home["lon"])
            for p in places:
                self._poly(cv, view, d, gc_points(h, (p["lat"], p["lon"])), COL_LINE + (alpha,), w)
        r = float(st["dot_size"]) * cv.scale
        font = get_font(13 * cv.scale)
        stroke = max(1, int(cv.scale * 1.2))
        taken = []
        for p in places:
            x, y, z = view.project(p["lon"], p["lat"])
            if float(z) < 0.05:
                continue
            X, Y = cv.px(float(x), float(y))
            X, Y = float(X), float(Y)
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=COL_DOT + (255,), outline=(0, 0, 0, 170))
            if st["show_labels"]:
                self._label(cv, d, font, stroke, taken, X + r + 4 * cv.scale, Y, self._name(p))
        if has_home and st["show_home"]:
            x, y, z = view.project(home["lon"], home["lat"])
            if float(z) >= 0.05:
                X, Y = cv.px(float(x), float(y))
                X, Y = float(X), float(Y)
                R = r * 1.9
                d.ellipse([X - R, Y - R, X + R, Y + R], outline=(255, 255, 255, 230),
                          width=max(1, int(cv.scale * 1.5)))
                d.ellipse([X - r, Y - r, X + r, Y + r], fill=(255, 255, 255, 255))
                if st["show_labels"]:
                    self._label(cv, d, font, stroke, taken, X + R + 4 * cv.scale, Y, self._name(home))
        cv.composite(layer)

    @staticmethod
    def _name(entry):
        """Display name: the resolved place name if known, else the capitalized input."""
        found = (entry.get("found") or "").split(",")[0].strip()
        return found or entry["place"].strip().title()

    @staticmethod
    def _label(cv, d, font, stroke, taken, x, y, text):
        w = font.getlength(text)
        l, t, r, b = font.getbbox("Ag")
        box = [x, y - (b - t) / 2, x + w, y + (b - t) / 2]
        if any(_overlap(box, o) for o in taken) or not cv.box_free(box):
            return
        taken.append(box)
        cv.reserve(box)
        d.text((x, y), text, font=font, fill=(255, 255, 255, 255), anchor="lm",
               stroke_width=stroke, stroke_fill=(0, 0, 0, 230))


MODULE = TravelModule
