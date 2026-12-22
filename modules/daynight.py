import datetime as dt
import math
import numpy as np
from PIL import Image, ImageChops, ImageDraw
from module_api import Module, overlay


def sun_position(t_utc):
    """Subsolar point (lon, lat) in degrees for a UTC time."""
    jd = t_utc.timestamp() / 86400.0 + 2440587.5
    n = jd - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    dec = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    gmst = (280.46061837 + 360.98564736629 * n) % 360
    lon = (math.degrees(ra) - gmst + 180) % 360 - 180
    return lon, math.degrees(dec)


class DayNightModule(Module):
    name = "daynight"
    title = "Day and night"
    order = 5   # below the grid and all other modules
    default_settings = {
        "enabled": True,
        "interval_min": 5,
        "show_sun": True,
        "night_opacity": 215,
        "day_boost": 16,          # 0..255, brightening of the day side
        "time_offset_h": 0.0,     # for testing: shift the time forwards/backwards
    }
    settings_schema = Module.settings_schema + [
        {"key": "day_boost", "label": "Day brightening", "type": "int",
         "min": 0, "max": 255},
        {"key": "night_opacity", "label": "Night opacity", "type": "int",
         "min": 0, "max": 255},
        {"key": "show_sun", "label": "Mark the sun", "type": "bool"},
        {"key": "time_offset_h", "label": "Time offset (h, test)",
         "type": "float", "min": -24, "max": 24},
    ]

    def fetch(self):
        now = dt.datetime.now(dt.timezone.utc)
        now += dt.timedelta(hours=float(self.settings["time_offset_h"]))
        lon, lat = sun_position(now)
        return {"time": now, "sun_lon": lon, "sun_lat": lat}

    def draw(self, cv, view):
        if not self.data:
            return
        sun_lon, sun_lat = self.data["sun_lon"], self.data["sun_lat"]

        # sun vector in view space
        px, py, pz = view.project(sun_lon, sun_lat)
        sx = float((px - view.cx) / view.r)
        sy = float(-(py - view.cy) / view.r)
        sz = float(pz)

        N = 600
        lin = np.linspace(-1, 1, N)
        X, Y = np.meshgrid(lin, -lin)
        rr = X * X + Y * Y
        Z = np.sqrt(np.clip(1 - rr, 0, None))
        s = X * sx + Y * sy + Z * sz          # sin(sun elevation)

        hi, lo = math.sin(math.radians(2)), math.sin(math.radians(-18))
        t = np.clip((hi - s) / (hi - lo), 0, 1)
        t = t * t * (3 - 2 * t)               # smooth transition

        night_a = (t * int(self.settings["night_opacity"])).astype(np.uint8)
        day_a = (np.clip(s, 0, 1) * int(self.settings["day_boost"])).astype(np.uint8)

        def make(rgb, a):
            arr = np.zeros((N, N, 4), np.uint8)
            arr[..., 0], arr[..., 1], arr[..., 2] = rgb
            arr[..., 3] = a
            return Image.fromarray(arr, "RGBA")

        img = Image.alpha_composite(make((0, 3, 14), night_a),
                                    make((255, 245, 215), day_a))

        size = int(2 * view.r * cv.scale)
        img = img.resize((size, size), Image.Resampling.BICUBIC)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))

        gx, gy = cv.px(view.cx, view.cy)
        layer, d = overlay(cv)
        layer.paste(img, (int(gx - size / 2), int(gy - size / 2)))

        if self.settings["show_sun"] and pz > 0:
            X0, Y0 = cv.px(px, py)
            for r, a in ((16, 60), (10, 120), (6, 255)):
                r *= cv.scale
                d.ellipse([X0 - r, Y0 - r, X0 + r, Y0 + r],
                          fill=(255, 220, 90, a))
        cv.composite(layer)


MODULE = DayNightModule
