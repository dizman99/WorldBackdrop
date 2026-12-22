import importlib
import json
import math
import os
import ssl
import time
import urllib.request

import numpy as np
from sgp4.api import Satrec, SatrecArray

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay, visible_runs

UA = "WorldBackdrop/0.1 (desktop wallpaper)"
INFO_FILE = os.path.join(backdrop.APP_DIR, "satellites_info.json")
STATE_FILE = os.path.join(backdrop.APP_DIR, "satellites_state.json")
TRAVEL_FILE = os.path.join(backdrop.APP_DIR, "travel_places.json")

GP_URL = "https://celestrak.org/NORAD/elements/gp.php?{q}&FORMAT=TLE"
SOURCES = {"stations": "GROUP=STATIONS", "hubble": "CATNR=20580", "gps-ops": "GROUP=GPS-OPS",
           "galileo": "GROUP=GALILEO", "starlink": "GROUP=STARLINK"}
GROUPS = [
    ("Space stations and telescope", [("stations", "Space stations"),
                                      ("hubble", "Hubble Space Telescope")]),
    ("Navigation", [("gps-ops", "GPS"), ("galileo", "Galileo")]),
    ("Constellations", [("starlink", "Starlink")]),
]
PRESETS = [("Default", ["stations", "hubble", "gps-ops", "galileo", "starlink"]),
           ("Stations only", ["stations", "hubble"]),
           ("None", [])]
COLORS = {"stations": (255, 255, 255), "hubble": (255, 226, 120), "gps-ops": (130, 255, 175),
          "galileo": (130, 205, 255), "starlink": (175, 200, 255)}
# NORAD catalog number -> (key, display name); these get a ground track, a label and passes
NAMED = {25544: ("iss", "ISS"), 48274: ("tiangong", "Tiangong"), 20580: ("hubble", "Hubble")}

REFRESH_S = 3 * 3600            # CelesTrak updates about every 2 hours: one download per group
RETRY_S = 30 * 60
MAX_TLE_AGE_S = 21 * 86400
LEO_MAX_KM = 2000.0             # higher orbits are marked at their sub-satellite point
R_EARTH = 6371.0
A_WGS = 6378.137
E2 = 0.00669437999014
TRACK_MIN = 45
PASS_DAYS = 5
PASS_STEP_S = 30
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


# ---------- Network ----------
def _ssl_context():
    try:
        ts = importlib.import_module("truststore")
        return ts.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


_CTX = _ssl_context()


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return r.read()


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:
        print(f"[satellites] could not save {os.path.basename(path)}: {e!r}")


def _tle_path(key):
    return os.path.join(backdrop.APP_DIR, f"sat_{key}.tle")


def parse_tle(text):
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    out = []
    i = 0
    while i + 2 < len(lines):
        if lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            name = lines[i].strip()
            if name.startswith("0 "):
                name = name[2:]
            out.append((name, lines[i + 1], lines[i + 2]))
            i += 3
        else:
            i += 1
    return out


def ensure_tle(key, now):
    """Local TLE file for a group; downloads at most every REFRESH_S (fair use of CelesTrak)."""
    path = _tle_path(key)
    state = _load_json(STATE_FILE) or {}
    st = state.get(key, {})
    need = (not os.path.exists(path)) or now - float(st.get("ok", 0)) >= REFRESH_S
    if need and now - float(st.get("try", 0)) >= RETRY_S:
        st["try"] = now
        try:
            text = _get(GP_URL.format(q=SOURCES[key])).decode("utf-8", "replace")
            if not parse_tle(text):
                raise ValueError("no element sets in the answer")
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
            st["ok"] = now
            print(f"[satellites] {key}: element sets updated")
        except Exception as e:
            print(f"[satellites] {key}: download failed: {e!r}")
        state[key] = st
        _save_json(STATE_FILE, state)
    if os.path.exists(path) and now - os.path.getmtime(path) < MAX_TLE_AGE_S:
        return path
    return None


# ---------- Orbit math ----------
def time_arrays(ts):
    """Unix times -> (jd, fr) for SGP4 and the total Julian date."""
    jt = np.asarray(ts, float) / 86400.0 + 2440587.5
    jd = np.floor(jt)
    return jd, jt - jd, jt


def gmst_rad(jt):
    return np.radians((280.46061837 + 360.98564736629 * (jt - 2451545.0)) % 360.0)


def teme_to_geo(r, gm):
    """TEME position (km) -> east longitude, geodetic latitude (deg), altitude (km), ECEF x, y."""
    x, y, z = r[..., 0], r[..., 1], r[..., 2]
    c, s = np.cos(gm), np.sin(gm)
    xe = c * x + s * y
    ye = -s * x + c * y
    p = np.hypot(xe, ye)
    lat = np.arctan2(z, p * (1 - E2))
    with np.errstate(all="ignore"):
        for _ in range(4):
            n = A_WGS / np.sqrt(1 - E2 * np.sin(lat) ** 2)
            lat = np.arctan2(z, p * (1 - E2 * n / (n + p / np.cos(lat) - n)))
        n = A_WGS / np.sqrt(1 - E2 * np.sin(lat) ** 2)
        alt = p / np.cos(lat) - n
    return np.degrees(np.arctan2(ye, xe)), np.degrees(lat), alt, xe, ye


def sun_dir(jt):
    """Unit vector towards the Sun (low-precision, equatorial frame), shape (n, 3)."""
    n = np.asarray(jt, float) - 2451545.0
    g = np.radians((357.528 + 0.9856003 * n) % 360.0)
    lam = np.radians((280.460 + 0.9856474 * n) % 360.0 + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = np.radians(23.439 - 0.0000004 * n)
    return np.column_stack([np.cos(lam), np.cos(eps) * np.sin(lam), np.sin(eps) * np.sin(lam)])


def find_passes(sat, lat0, lon0, t0, min_el):
    """Passes over (lat0, lon0) in the next PASS_DAYS days, with a visibility flag."""
    ts = t0 + np.arange(0, PASS_DAYS * 86400, PASS_STEP_S)
    jd, fr, jt = time_arrays(ts)
    e, r, _v = sat.sgp4_array(jd, fr)
    gm = gmst_rad(jt)
    _lo, _la, _al, xe, ye = teme_to_geo(r, gm)
    ze = r[:, 2]
    la, lo = math.radians(lat0), math.radians(lon0)
    n0 = A_WGS / math.sqrt(1 - E2 * math.sin(la) ** 2)
    ox, oy, oz = (n0 * math.cos(la) * math.cos(lo), n0 * math.cos(la) * math.sin(lo),
                  n0 * (1 - E2) * math.sin(la))
    dx, dy, dz = xe - ox, ye - oy, ze - oz
    east = -math.sin(lo) * dx + math.cos(lo) * dy
    north = -math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy + math.cos(la) * dz
    up = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
    elev = np.degrees(np.arctan2(up, np.hypot(east, north)))
    az = np.degrees(np.arctan2(east, north)) % 360.0
    sd = sun_dir(jt)
    # observer in the equatorial frame (rotate ECEF back by GMST) -> Sun elevation
    c, s = np.cos(gm), np.sin(gm)
    ox_i, oy_i = c * ox - s * oy, s * ox + c * oy
    oh = np.column_stack([ox_i, oy_i, np.full_like(ox_i, oz)])
    oh = oh / np.linalg.norm(oh, axis=1)[:, None]
    sun_el = np.degrees(np.arcsin(np.clip((oh * sd).sum(axis=1), -1, 1)))
    proj = (r * sd).sum(axis=1)
    perp = np.sqrt(np.maximum((r * r).sum(axis=1) - proj ** 2, 0.0))
    sunlit = ~((proj < 0) & (perp < R_EARTH))
    ok = (e == 0) & (elev >= min_el)
    vis = ok & sunlit & (sun_el <= -6.0)
    d = np.diff(np.r_[0, ok.astype(int), 0])
    passes = []
    for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
        k = a + int(np.argmax(elev[a:b]))
        passes.append({"start": float(ts[a]), "end": float(ts[b - 1]), "max_el": float(elev[k]),
                       "az0": float(az[a]), "az1": float(az[b - 1]),
                       "visible": bool(vis[a:b].any())})
    return passes


def compass(deg):
    return tr(COMPASS[int(((deg % 360.0) + 22.5) // 45) % 8])


def _overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


# ---------- Module ----------
class SatelliteModule(Module):
    name = "satellites"
    title = "Satellites"
    order = 27
    reserve_priority = 130
    default_settings = {
        "enabled": True,
        "interval_min": 10,
        "groups": ["stations", "hubble", "gps-ops", "galileo", "starlink"],
        "max_points": 6000,
        "dot_size": 1.4,
        "opacity": 75,
        "show_tracks": True,
        "show_labels": True,
        "show_passes": True,
        "min_elev": 10,
        "home_lat": None,
        "home_lon": None,
        "click_open": True,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 2)", "type": "int",
         "min": 2, "max": 1440},
        {"key": "groups", "label": "Satellite groups", "type": "multichoice",
         "groups": GROUPS, "presets": PRESETS},
        {"key": "max_points", "label": "Max. satellites per group", "type": "int",
         "min": 200, "max": 20000},
        {"key": "dot_size", "label": "Dot size", "type": "float", "min": 0.8, "max": 4.0},
        {"key": "opacity", "label": "Opacity (%)", "type": "int", "min": 10, "max": 100},
        {"key": "show_tracks", "label": "Show ground tracks (±45 min)", "type": "bool"},
        {"key": "show_labels", "label": "Show names", "type": "bool"},
        {"key": "show_passes", "label": "Compute passes over my location", "type": "bool"},
        {"key": "min_elev", "label": "Minimum pass elevation (°)", "type": "int",
         "min": 5, "max": 60},
        {"key": "home_lat", "label": "My latitude (empty = home from Travel)",
         "type": "optfloat", "min": -90, "max": 90},
        {"key": "home_lon", "label": "My longitude (empty = home from Travel)",
         "type": "optfloat", "min": -180, "max": 180},
        {"key": "click_open", "label": "Click on label opens details", "type": "bool"},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.cat = {}
        self.layout = {}

    def settings_changed(self, old, new):
        return self.data is None or any(old.get(k) != new.get(k) for k in (
            "enabled", "groups", "max_points", "show_passes", "min_elev", "home_lat", "home_lon"))

    # ---------- Data ----------
    def _catalog(self, key, now):
        path = ensure_tle(key, now)
        if path is None:
            self.cat.pop(key, None)
            return None
        mt = os.path.getmtime(path)
        c = self.cat.get(key)
        if c and c["mtime"] == mt:
            return c
        with open(path, encoding="utf-8") as f:
            tles = parse_tle(f.read())
        sats, ids = [], []
        for _name, l1, l2 in tles:
            try:
                s = Satrec.twoline2rv(l1, l2)
                i = int(l1[2:7])
            except Exception:
                continue
            sats.append(s)
            ids.append(i)
        c = {"mtime": mt, "sats": sats, "ids": ids, "arr": SatrecArray(sats) if sats else None}
        self.cat[key] = c
        print(f"[satellites] {key}: {len(sats)} objects")
        return c

    def _home(self):
        st = self.settings
        la, lo = st.get("home_lat"), st.get("home_lon")
        if la is not None and lo is not None:
            return float(la), float(lo), tr("Manual position")
        h = (_load_json(TRAVEL_FILE) or {}).get("home")
        if h and h.get("lat") is not None and h.get("lon") is not None:
            return float(h["lat"]), float(h["lon"]), str(h.get("place") or "")
        return None

    def fetch(self):
        now = time.time()
        st = self.settings
        sel = [g for g in st.get("groups", []) if g in SOURCES]
        jd1, fr1, jt1 = time_arrays([now])
        gm1 = gmst_rad(jt1)
        home = self._home() if st["show_passes"] else None
        min_el = int(st["min_elev"])
        maxp = max(200, min(20000, int(st["max_points"])))
        groups, named = {}, {}
        rng = np.random.default_rng(1)
        for g in sel:
            c = self._catalog(g, now)
            if not c or c["arr"] is None:
                continue
            e, r, _v = c["arr"].sgp4(jd1, fr1)
            lon, lat, alt, _x, _y = teme_to_geo(r[:, 0, :], gm1[0])
            good = (e[:, 0] == 0) & np.isfinite(alt) & (alt > 100)
            idx = np.flatnonzero(good)
            for k in idx:
                nm = NAMED.get(c["ids"][k])
                if nm and nm[0] not in named:
                    named[nm[0]] = self._named(nm, c["sats"][k], now, home, min_el,
                                               float(lat[k]), float(lon[k]), float(alt[k]))
            if len(idx) > maxp:
                idx = np.sort(rng.choice(idx, maxp, replace=False))
            groups[g] = {"lon": lon[idx].astype(np.float32), "lat": lat[idx].astype(np.float32),
                         "alt": alt[idx].astype(np.float32)}
        data = {"ts": now, "groups": groups, "named": list(named.values()), "home": home}
        _save_json(INFO_FILE, {"ts": now, "home": home, "sats": [
            {k: v for k, v in n.items() if k != "track"} for n in data["named"]]})
        print(f"[satellites] {sum(len(v['lon']) for v in groups.values())} objects, "
              f"{len(data['named'])} named")
        return data

    @staticmethod
    def _named(nm, sat, now, home, min_el, lat, lon, alt):
        ts = now + np.arange(-TRACK_MIN, TRACK_MIN + 1) * 60.0
        jd, fr, jt = time_arrays(ts)
        _e, r, _v = sat.sgp4_array(jd, fr)
        tlon, tlat, talt, _x, _y = teme_to_geo(r, gmst_rad(jt))
        passes = []
        if home is not None and alt < LEO_MAX_KM:
            try:
                passes = find_passes(sat, home[0], home[1], now, min_el)[:10]
            except Exception as e:
                print(f"[satellites] passes for {nm[1]}: {e!r}")
        return {"key": nm[0], "name": nm[1], "lat": lat, "lon": lon, "alt": alt,
                "passes": passes,
                "track": (tlon.tolist(), tlat.tolist(), talt.tolist(), TRACK_MIN)}

    # ---------- Drawing ----------
    def draw(self, cv, view):
        D = self.data
        if not D or (not D["groups"] and not D["named"]):
            return
        st = self.settings
        layer, d = overlay(cv)
        a = int(255 * max(10, min(100, int(st["opacity"]))) / 100)
        ds = float(st["dot_size"]) * cv.scale
        lw = max(1, int(cv.scale))
        for g, G in D["groups"].items():
            col = COLORS.get(g, (255, 255, 255)) + (a,)
            alt = G["alt"].astype(float)
            leo = alt < LEO_MAX_KM
            R = np.where(leo, 1.0 + alt / R_EARTH, 1.0)
            x, y, z = view.unit(G["lon"].astype(float), G["lat"].astype(float))
            ok = (z > 0) | (np.hypot(x * R, y * R) > 1.0)
            X = view.cx + view.r * x * R
            Y = view.cy - view.r * y * R
            PX, PY = cv.px(X[ok], Y[ok])
            for u, v, low in zip(PX.tolist(), PY.tolist(), leo[ok].tolist()):
                if low:
                    d.ellipse([u - ds, v - ds, u + ds, v + ds], fill=col)
                else:
                    r2 = ds * 1.8
                    d.ellipse([u - r2, v - r2, u + r2, v + r2], outline=col, width=lw)
        boxes = self._named_layer(cv, view, d, D, a)
        self.layout[cv.mon_idx] = (time.time(), cv.rect, (cv.sw, cv.sh), boxes)
        if st["show_credit"]:
            cv.add_credit(tr("Orbits: CelesTrak"))
        cv.composite(layer)

    def _named_layer(self, cv, view, d, D, a):
        st = self.settings
        font = get_font(13 * cv.scale)
        l0, t0, r0, b0 = font.getbbox("Ag")
        th = b0 - t0
        pad = 5 * cv.scale
        gap = 9 * cv.scale
        rise = 6 * cv.scale
        lw = max(1, int(cv.scale))
        img_w, img_h = cv.img.size
        slots = ((1, -1), (1, 1), (-1, -1), (-1, 1))
        taken, boxes = [], []
        now = time.time()
        for n in D["named"]:
            col = COLORS["hubble"] if n["key"] == "hubble" else COLORS["stations"]
            lo, la, al, k0 = n["track"]
            R = 1.0 + np.asarray(al) / R_EARTH
            x, y, z = view.unit(np.asarray(lo), np.asarray(la))
            X = view.cx + view.r * x * R
            Y = view.cy - view.r * y * R
            ok = (z > 0) | (np.hypot(x * R, y * R) > 1.0)
            if st["show_tracks"]:
                for lo_i, hi_i, alpha in ((0, k0 + 1, 90), (k0, len(lo), 200)):
                    for s0, s1 in visible_runs(ok[lo_i:hi_i]):
                        if s1 - s0 >= 2:
                            d.line(cv.points(X[lo_i + s0:lo_i + s1], Y[lo_i + s0:lo_i + s1]),
                                   fill=col + (alpha,), width=lw)
            ux, uy, uz = view.unit(n["lon"], n["lat"])
            Rn = 1.0 + n["alt"] / R_EARTH
            if not (float(uz) > 0 or math.hypot(float(ux) * Rn, float(uy) * Rn) > 1.0):
                continue
            PX, PY = cv.px(view.cx + view.r * float(ux) * Rn, view.cy - view.r * float(uy) * Rn)
            u, v = float(PX), float(PY)
            r = 4.2 * cv.scale
            d.ellipse([u - r, v - r, u + r, v + r], fill=col + (255,), outline=(0, 0, 0, 220))
            if not st["show_labels"]:
                continue
            text = n["name"]
            nxt = next((p for p in n["passes"] if p["visible"] and p["end"] > now), None)
            if nxt is not None:
                text += " · " + time.strftime(tr("%m-%d %H:%M"), time.localtime(nxt["start"]))
            w = font.getlength(text) + 2 * pad
            bh = th + 2 * pad
            for sx, sy in slots:
                bx = u + gap if sx > 0 else u - gap - w
                by = v - bh - rise if sy < 0 else v + rise
                box = [bx, by, bx + w, by + bh]
                if box[0] < 0 or box[1] < 0 or box[2] > img_w or box[3] > img_h:
                    continue
                test = [box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3]
                if any(_overlap(test, o) for o in taken) or not cv.box_free(box):
                    continue
                taken.append(box)
                cv.reserve(box)
                cy = (box[1] + box[3]) / 2
                d.line([(u, v), (box[0] if sx > 0 else box[2], cy)], fill=col + (220,), width=lw)
                d.rounded_rectangle(box, radius=4 * cv.scale, fill=(8, 14, 28, 190),
                                    outline=col + (230,), width=lw)
                d.text((box[0] + pad, cy), text, font=font, fill=(255, 255, 255, 255),
                       anchor="lm")
                boxes.append((n["key"], *box))
                break
        return boxes

    def hit(self, x, y):
        entries = list(self.layout.values())
        if not entries or not self.settings.get("click_open", True):
            return None
        newest = max(e[0] for e in entries)
        for ts, rect, size, boxes in entries:
            if ts < newest - 120:
                continue
            l, t, r, b = rect
            if l <= x <= r and t <= y <= b:
                px = (x - l) / (r - l) * size[0] * backdrop.SS
                py = (y - t) / (b - t) * size[1] * backdrop.SS
                for iid, x0, y0, x1, y1 in boxes:
                    if x0 <= px <= x1 and y0 <= py <= y1:
                        return iid
                return None
        return None


MODULE = SatelliteModule
