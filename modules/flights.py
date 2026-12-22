import json
import math
import os
import re
import time
import urllib.error
import urllib.request

import numpy as np

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay, visible_runs

R_KM = 6371.0
MAX_FLIGHTS = 8
DAILY_BUDGET = 450
CACHE_FILE = os.path.join(backdrop.APP_DIR, "flight_routes.json")
PALETTE = [(255, 196, 80), (120, 220, 255), (255, 130, 170),
           (160, 255, 150), (200, 160, 255)]

_R = [(0, -1.0), (0.14, -0.6), (0.14, -0.2), (0.95, 0.25), (0.95, 0.42),
      (0.14, 0.18), (0.12, 0.62), (0.38, 0.82), (0.38, 0.95), (0, 0.85)]
PLANE = _R + [(-x, y) for x, y in reversed(_R[1:-1])]


# ---------- Geometry ----------
def _vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])


def _ll(v):
    v = v / np.linalg.norm(v)
    return math.degrees(math.asin(max(-1.0, min(1.0, float(v[2]))))), \
        math.degrees(math.atan2(float(v[1]), float(v[0])))


def gc_points(a, b, step_deg=1.0):
    va, vb = _vec(*a), _vec(*b)
    ang = math.acos(max(-1.0, min(1.0, float(va @ vb))))
    s = math.sin(ang)
    if s < 1e-6:
        return [a, b]
    n = max(2, int(math.degrees(ang) / step_deg) + 1)
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append(_ll((math.sin((1 - t) * ang) * va + math.sin(t * ang) * vb) / s))
    return pts


def advance(lat, lon, brg_deg, dist_km):
    d = dist_km / R_KM
    b = math.radians(brg_deg)
    la, lo = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(b))
    lo2 = lo + math.atan2(math.sin(b) * math.sin(d) * math.cos(la),
                          math.cos(d) - math.sin(la) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180


# ---------- Network ----------
def http_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "WorldBackdrop/0.1",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def lookup_route(cs):
    try:
        js = http_json(f"https://api.adsbdb.com/v0/callsign/{cs}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    resp = js.get("response")
    fr = resp.get("flightroute") if isinstance(resp, dict) else None
    if not fr:
        return None
    o, d = fr["origin"], fr["destination"]

    def ap(a):
        return {"iata": a.get("iata_code") or a.get("icao_code") or "?",
                "lat": a["latitude"], "lon": a["longitude"]}
    return {"callsign_icao": fr.get("callsign_icao") or cs, "o": ap(o), "d": ap(d)}


def lookup_position(cs):
    js = http_json(f"https://api.adsb.lol/v2/callsign/{cs}")
    for ac in js.get("ac") or []:
        if ac.get("lat") is None or ac.get("lon") is None:
            continue
        alt = ac.get("alt_baro")
        return {"lat": ac["lat"], "lon": ac["lon"],
                "track": ac.get("track") if ac.get("track") is not None else ac.get("true_heading"),
                "gs": ac.get("gs") or 0, "ground": alt == "ground",
                "alt_ft": alt if isinstance(alt, (int, float)) else None,
                "ts": time.time()}
    return None


# ---------- Module ----------
class FlightsModule(Module):
    name = "flights"
    reserve_priority = 0      # the user's own flights get the first pick of label space
    title = "My flights"
    order = 40
    default_settings = {
        "enabled": True,
        "interval_min": 10,
        "watchlist": "LH400",
        "grounded_poll_min": 30,
        "show_inactive": True,
        "show_labels": True,
        "show_airports": True,
        "plane_size": 26,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 5)", "type": "int",
         "min": 5, "max": 120},
        {"key": "watchlist", "label": "Flight numbers (comma separated)", "type": "text"},
        {"key": "grounded_poll_min", "label": "Check interval on the ground (min)",
         "type": "int", "min": 10, "max": 720},
        {"key": "show_inactive", "label": "Show route without active flight", "type": "bool"},
        {"key": "show_labels", "label": "Show flight number", "type": "bool"},
        {"key": "show_airports", "label": "Show airports", "type": "bool"},
        {"key": "plane_size", "label": "Aircraft size", "type": "int", "min": 12, "max": 70},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.state = {}
        self.block_until = 0.0

    def settings_changed(self, old, new):
        return (self.data is None or old.get("enabled") != new.get("enabled")
                or old.get("watchlist") != new.get("watchlist"))

    # ---- Data ----
    def _ids(self):
        out = []
        for part in re.split(r"[,;]", self.settings.get("watchlist", "")):
            fid = re.sub(r"\s+", "", part).upper()
            if fid and fid not in out:
                out.append(fid)
        return out

    @staticmethod
    def _load_cache():
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @staticmethod
    def _save_cache(cache):
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(cache, f)
        except Exception:
            pass

    def fetch(self):
        now = time.time()
        if now < self.block_until:
            return self.data or []
        ids = self._ids()

        ids = ids[:MAX_FLIGHTS]
        eff_min = max(float(self.settings["interval_min"]),
                      math.ceil(len(ids) * 1440 / DAILY_BUDGET))

        self.state = {k: v for k, v in self.state.items() if k in ids}
        cache = self._load_cache()
        grounded = max(float(self.settings["grounded_poll_min"]), eff_min) * 60
        items = []
        try:
            for fid in ids:
                st = self.state.setdefault(fid, {"pos": None, "next": 0.0})
                ent = cache.get(fid)
                ttl = 86400 if (ent and ent["route"]) else 6 * 3600
                if ent is None or now - ent["ts"] > ttl:
                    ent = cache[fid] = {"ts": now, "route": lookup_route(fid)}
                route = ent["route"]
                cs = (route or {}).get("callsign_icao") or fid
                if now >= st["next"]:
                    pos = lookup_position(cs)
                    st["pos"] = pos
                    st["next"] = now + eff_min * 60 * 0.9 if pos else now + grounded
                items.append({"id": fid, "callsign": cs, "route": route, "pos": st["pos"]})
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = int(e.headers.get("Retry-After", "3600") or 3600)
                self.block_until = now + wait
                print(f"[flights] rate limit reached, pausing for {wait} s")
                return self.data or []
            raise
        finally:
            self._save_cache(cache)
        per_day = len(ids) * 1440 / max(1.0, eff_min)
        print(f"[flights] {len(items)} flights, {sum(1 for i in items if i['pos'])} airborne"
              f" (at most about {per_day:.0f} requests/day)")
        return items

    # ---- Drawing ----
    @staticmethod
    def _current(pos, now):
        age = min(now - pos["ts"], 1200)
        if pos["gs"] and pos["track"] is not None and not pos["ground"] and age > 5:
            return advance(pos["lat"], pos["lon"], pos["track"], pos["gs"] * 1.852 * age / 3600)
        return pos["lat"], pos["lon"]

    @staticmethod
    def _poly(cv, view, d, pts, col, w, dashed):
        lat = np.array([p[0] for p in pts])
        lon = np.array([p[1] for p in pts])
        x, y, z = view.project(lon, lat)
        for a, b in visible_runs(z):
            X, Y = cv.px(x[a:b], y[a:b])
            P = list(zip(X.tolist(), Y.tolist()))
            if dashed:
                for j in range(len(P) - 1):
                    if (j // 2) % 2 == 0:
                        d.line([P[j], P[j + 1]], fill=col, width=w)
            elif len(P) >= 2:
                d.line(P, fill=col, width=w, joint="curve")

    @staticmethod
    def _plane(cv, view, d, cur, track, size):
        x, y, z = view.project(cur[1], cur[0])
        if z < 0.05:
            return None
        x, y = float(x), float(y)
        ang = 0.0
        if track is not None:
            la2, lo2 = advance(cur[0], cur[1], track, 150)
            x2, y2, _ = view.project(lo2, la2)
            ang = math.atan2(float(x2) - x, -(float(y2) - y))
        X, Y = cv.px(x, y)
        X, Y = float(X), float(Y)
        ca, sa = math.cos(ang), math.sin(ang)

        def tf(k):
            return [(X + (px * ca - py * sa) * size * k / 2,
                     Y + (px * sa + py * ca) * size * k / 2) for px, py in PLANE]
        d.polygon(tf(1.28), fill=(0, 0, 0, 170))
        d.polygon(tf(1.0), fill=(255, 255, 255, 255))
        return X, Y

    def reserve(self, cv, view):
        """Claim label space for airports, aircraft and flight labels (approximate boxes)."""
        if not self.data:
            return
        st = self.settings
        now = time.time()
        size = float(st["plane_size"]) * cv.scale
        font = get_font(13 * cv.scale)
        l0, t0, r0, b0 = font.getbbox("Ag")
        h = b0 - t0
        for it in self.data:
            pos, route = it["pos"], it["route"]
            if not pos and not st["show_inactive"]:
                continue
            cur = self._current(pos, now) if pos else None
            if route and st["show_airports"]:
                for ap in (route["o"], route["d"]):
                    x, y, z = view.project(ap["lon"], ap["lat"])
                    if z > 0.05:
                        X, Y = cv.px(float(x), float(y))
                        X, Y = float(X), float(Y)
                        w = font.getlength(ap["iata"])
                        cv.reserve((X - 4 * cv.scale, Y - 4 * cv.scale - h,
                                    X + 6 * cv.scale + w, Y + 4 * cv.scale))
            if cur:
                x, y, z = view.project(cur[1], cur[0])
                if z > 0.05:
                    X, Y = cv.px(float(x), float(y))
                    X, Y = float(X), float(Y)
                    box = [X - 0.6 * size, Y - 0.6 * size, X + 0.6 * size, Y + 0.6 * size]
                    if st["show_labels"]:
                        label = it["id"] + ("  FL000" if pos["alt_ft"] else "")
                        box[2] = max(box[2], X + 0.7 * size + font.getlength(label))
                    cv.reserve(box)

    def draw(self, cv, view):
        if not self.data:
            return
        st = self.settings
        layer, d = overlay(cv)
        now = time.time()
        w = max(1, int(1.8 * cv.scale))
        size = float(st["plane_size"]) * cv.scale
        font = get_font(13 * cv.scale)
        stroke = max(1, int(cv.scale * 1.3))
        for i, it in enumerate(self.data):
            pos, route = it["pos"], it["route"]
            if not pos and not st["show_inactive"]:
                continue
            c = PALETTE[i % len(PALETTE)]
            col = c + (235,)
            dim = c + (110,)
            cur = self._current(pos, now) if pos else None
            if route:
                a = (route["o"]["lat"], route["o"]["lon"])
                b = (route["d"]["lat"], route["d"]["lon"])
                path = gc_points(a, b)
                if cur:
                    vc = _vec(*cur)
                    k = max(range(len(path)), key=lambda j: float(_vec(*path[j]) @ vc))
                    self._poly(cv, view, d, path[:k + 1] + [cur], col, w, False)
                    self._poly(cv, view, d, [cur] + path[k + 1:], dim, w, True)
                else:
                    self._poly(cv, view, d, path, dim, w, True)
                if st["show_airports"]:
                    for ap in (route["o"], route["d"]):
                        x, y, z = view.project(ap["lon"], ap["lat"])
                        if z > 0.05:
                            X, Y = cv.px(float(x), float(y))
                            r = 3.5 * cv.scale
                            d.ellipse([X - r, Y - r, X + r, Y + r], fill=col)
                            d.text((X + 6 * cv.scale, Y - 4 * cv.scale), ap["iata"],
                                   font=font, fill=(255, 255, 255, 255), anchor="lb",
                                   stroke_width=stroke, stroke_fill=(0, 0, 0, 230))
            if cur:
                xy = self._plane(cv, view, d, cur, pos["track"], size)
                if xy and st["show_labels"]:
                    label = it["id"]
                    if pos["alt_ft"]:
                        label += f"  FL{int(pos['alt_ft'] // 100):03d}"
                    d.text((xy[0] + 0.7 * size, xy[1]), label, font=font,
                           fill=(255, 255, 255, 255), anchor="lm",
                           stroke_width=stroke, stroke_fill=(0, 0, 0, 230))
        if st["show_credit"]:
            cv.add_credit(tr("Flight data: adsb.lol (ODbL) · Routes: adsbdb.com"))
        cv.composite(layer)


MODULE = FlightsModule
