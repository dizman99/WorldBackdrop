import gzip
import json
import math
import os
import time
import urllib.error
import urllib.request

import numpy as np

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay

R_KM = 6371.0
URL = "https://opensky-network.org/api/states/all"
STATE_FILE = os.path.join(backdrop.APP_DIR, "traffic_state.json")
CACHE_FILE = os.path.join(backdrop.APP_DIR, "traffic_cache.npz")

# OpenSky free tier (anonymous): 400 credits/day, a global request costs 4 credits
MIN_GAP_S = 15 * 60
MAX_ATTEMPTS_24H = 98
RETRY_GAP_S = 120


def advance_np(lat, lon, brg_deg, dist_km):
    d = dist_km / R_KM
    b = np.radians(brg_deg)
    la, lo = np.radians(lat), np.radians(lon)
    la2 = np.arcsin(np.sin(la) * np.cos(d) + np.cos(la) * np.sin(d) * np.cos(b))
    lo2 = lo + np.arctan2(np.sin(b) * np.sin(d) * np.cos(la),
                          np.cos(d) - np.sin(la) * np.sin(la2))
    return np.degrees(la2), (np.degrees(lo2) + 540) % 360 - 180


class TrafficModule(Module):
    name = "traffic"
    title = "Air traffic"
    order = 25
    default_settings = {
        "enabled": True,
        "interval_min": 20,
        "max_points": 2500,
        "dot_size": 1.6,
        "opacity": 70,
        "color_by_alt": True,
        "trails": True,
        "trail_len": 14,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, 15–120; free-tier limit)",
         "type": "int", "min": 15, "max": 120},
        {"key": "max_points", "label": "Max. aircraft (dots)", "type": "int",
         "min": 200, "max": 8000},
        {"key": "dot_size", "label": "Dot size", "type": "float", "min": 0.8, "max": 4.0},
        {"key": "opacity", "label": "Opacity (%)", "type": "int", "min": 10, "max": 100},
        {"key": "color_by_alt", "label": "Color by altitude", "type": "bool"},
        {"key": "trails", "label": "Trails (direction of flight)", "type": "bool"},
        {"key": "trail_len", "label": "Trail length", "type": "int", "min": 4, "max": 40},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.block_until = 0.0

    def settings_changed(self, old, new):
        return self.data is None or old.get("enabled") != new.get("enabled")

    # ---- Persistence ----
    @staticmethod
    def _load_state():
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                s = json.load(f)
            return {"last_ok": float(s.get("last_ok", 0)), "attempts": list(s.get("attempts", []))}
        except Exception:
            return {"last_ok": 0.0, "attempts": []}

    @staticmethod
    def _save_state(s):
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(s, f)
        except Exception:
            pass

    @staticmethod
    def _load_cache():
        try:
            z = np.load(CACHE_FILE)
            return {k: z[k] for k in ("lat", "lon", "vel", "trk", "alt")} | {"ts": float(z["ts"])}
        except Exception:
            return None

    @staticmethod
    def _save_cache(d):
        try:
            np.savez_compressed(CACHE_FILE, lat=d["lat"], lon=d["lon"], vel=d["vel"],
                                trk=d["trk"], alt=d["alt"], ts=d["ts"])
        except Exception:
            pass

    # ---- Fetching ----
    def fetch(self):
        now = time.time()
        cur = self.data or self._load_cache()
        stt = self._load_state()
        att = [t for t in stt["attempts"] if now - t < 86400]
        stt["attempts"] = att

        def hold(reason):
            if cur is not None:
                return cur
            raise RuntimeError(reason)

        if now < self.block_until:
            return hold("paused because of rate limit")
        if cur is not None and now - stt["last_ok"] < MIN_GAP_S:
            return cur
        if len(att) >= MAX_ATTEMPTS_24H:
            return hold("daily free-tier request limit reached")
        if att and now - att[-1] < RETRY_GAP_S:
            return hold("waiting after the last attempt")

        att.append(now)
        self._save_state(stt)
        req = urllib.request.Request(URL, headers={"User-Agent": "WorldBackdrop/0.1",
                                                   "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    wait = int(e.headers.get("X-Rate-Limit-Retry-After-Seconds", "3600"))
                except ValueError:
                    wait = 3600
                self.block_until = now + wait
                print(f"[traffic] rate limit, pausing for {wait} s")
                return hold("rate limit")
            raise
        js = json.loads(raw)

        rows = []
        for s in js.get("states") or []:
            if s[5] is None or s[6] is None or s[8] or s[10] is None:
                continue
            if (s[9] or 0) < 40:
                continue
            alt = s[13] if s[13] is not None else s[7]
            rows.append((s[6], s[5], s[9], s[10], np.nan if alt is None else alt))
        a = np.array(rows, dtype=float).reshape(-1, 5)
        a = a[np.random.default_rng().permutation(len(a))]
        data = {"lat": a[:, 0], "lon": a[:, 1], "vel": a[:, 2], "trk": a[:, 3],
                "alt": a[:, 4], "ts": float(js.get("time") or now)}
        self._save_cache(data)
        stt["last_ok"] = now
        self._save_state(stt)
        print(f"[traffic] {len(a)} aircraft, requests in 24 h: {len(att)}/{MAX_ATTEMPTS_24H}")
        return data

    # ---- Drawing ----
    def draw(self, cv, view):
        D = self.data
        if not D or len(D["lat"]) == 0:
            return
        st = self.settings
        n = min(int(st["max_points"]), len(D["lat"]))
        lat, lon, vel, trk, alt = (D[k][:n] for k in ("lat", "lon", "vel", "trk", "alt"))
        age = min(max(time.time() - D["ts"], 0.0), 3600.0)
        lat, lon = advance_np(lat, lon, trk, vel * age / 1000.0)

        x, y, z = view.project(lon, lat)
        m = z > 0.05
        if not m.any():
            return
        lat, lon, trk, alt = lat[m], lon[m], trk[m], alt[m]
        x, y, z = x[m], y[m], z[m]

        if st["color_by_alt"]:
            alt = np.where(np.isnan(alt), 9000.0, alt)
            xp = [0, 3000, 7000, 11000]
            cr = np.interp(alt, xp, [255, 255, 190, 130])
            cg = np.interp(alt, xp, [150, 215, 235, 205])
            cb = np.interp(alt, xp, [90, 120, 255, 255])
        else:
            cr = np.full(len(x), 210.0)
            cg = np.full(len(x), 225.0)
            cb = np.full(len(x), 255.0)
        al = (st["opacity"] / 100.0) * 255 * np.clip(z * 2.5, 0.15, 1.0)

        layer, d = overlay(cv)
        r = float(st["dot_size"]) * cv.scale
        w = max(1, int(round(cv.scale * 0.9)))
        X, Y = cv.px(x, y)
        X, Y = X.tolist(), Y.tolist()

        if st["trails"]:
            la2, lo2 = advance_np(lat, lon, trk, 100.0)
            xa, ya, _ = view.project(lo2, la2)
            dx, dy = xa - x, ya - y
            nrm = np.maximum(np.hypot(dx, dy), 1e-6)
            tl = float(st["trail_len"])
            XT, YT = cv.px(x - dx / nrm * tl, y - dy / nrm * tl)
            XT, YT = XT.tolist(), YT.tolist()
            for i in range(len(X)):
                d.line([(XT[i], YT[i]), (X[i], Y[i])],
                       fill=(int(cr[i]), int(cg[i]), int(cb[i]), int(al[i] * 0.8)), width=w)

        for i in range(len(X)):
            d.ellipse([X[i] - r, Y[i] - r, X[i] + r, Y[i] + r],
                      fill=(int(cr[i]), int(cg[i]), int(cb[i]), int(al[i])))

        if st["show_credit"]:
            cv.add_credit(tr("Air traffic: OpenSky Network"))
        cv.composite(layer)


MODULE = TrafficModule
