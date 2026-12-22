import csv
import importlib
import json
import math
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

import numpy as np

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay

UA = "WorldBackdrop/0.1 (desktop wallpaper)"
CAT_FILE = os.path.join(backdrop.APP_DIR, "catastrophy_events.json")
GEO_FILE = os.path.join(backdrop.APP_DIR, "gdacs_geometry.json")
UCDP_FILE = os.path.join(backdrop.APP_DIR, "ucdp_candidate.csv")
UCDP_STATE = os.path.join(backdrop.APP_DIR, "ucdp_state.json")

GDACS_LIST = ("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
              "?eventlist=FL;DR;WF&fromdate={frm}&todate={to}&alertlevel=orange;red")
UCDP_PAGE = "https://ucdp.uu.se/downloads/"

MIN_GAP_S = 25 * 60            # GDACS: at most one list request per 25 minutes
UCDP_CHECK_S = 12 * 3600       # UCDP: look for a new file twice a day at most
UCDP_MAX_STALE_DAYS = 75       # older data sets are not shown at all
UCDP_MAX_BYTES = 300 * 1024 * 1024
WHERE_PREC_MAX = 3             # UCDP location precision: 1 exact ... 3 second-level admin area
CLUSTER_KM = 100.0
MAX_EVENTS = 40                # GDACS events per fetch (one geometry request each at most)

GDACS_CATS = {"FL": "flood", "DR": "drought", "WF": "fire"}
COLORS = {"flood": (40, 200, 235), "drought": (222, 166, 60),
          "fire": (255, 95, 40), "war": (215, 55, 150)}


# ---------- Network ----------
def _ssl_context():
    """OS certificate store via truststore if installed (gdacs.org sends an incomplete chain)."""
    try:
        ts = importlib.import_module("truststore")
        return ts.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


_CTX = _ssl_context()


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return r.read()


def _download(url, path, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = path + ".tmp"
    size = 0
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > UCDP_MAX_BYTES:
                raise RuntimeError("download too large")
            f.write(chunk)
    os.replace(tmp, path)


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
        print(f"[catastrophy] could not save {os.path.basename(path)}: {e!r}")


# ---------- Geometry ----------
def _thin(ring):
    """Drop points that are closer than a tolerance (relative to the ring size)."""
    pts = [(float(p[0]), float(p[1])) for p in ring if len(p) >= 2]
    if len(pts) < 4:
        return pts
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ext = max(max(xs) - min(xs), max(ys) - min(ys))
    tol = max(0.005, min(0.08, ext / 40.0))
    out = [pts[0]]
    for p in pts[1:-1]:
        if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= tol:
            out.append(p)
    out.append(pts[-1])
    return [[round(x, 3), round(y, 3)] for x, y in out]


def _rings_from_geojson(gj):
    """Outer rings of all (Multi)Polygon features; holes are ignored."""
    rings = []
    for feat in gj.get("features", []):
        g = feat.get("geometry") or {}
        t, c = g.get("type"), g.get("coordinates")
        if not c:
            continue
        if t == "Polygon":
            rings.append(c[0])
        elif t == "MultiPolygon":
            rings.extend(poly[0] for poly in c if poly)
    out = [_thin(r) for r in rings]
    return [r for r in out if len(r) >= 3]


def _ring_array(ring):
    """-> array (N, 2) lon/lat with continuous longitudes (no jump at the date line)."""
    a = np.array(ring, float)[:, :2]
    a[:, 0] = np.degrees(np.unwrap(np.radians(a[:, 0])))
    if not np.allclose(a[0], a[-1]):
        a = np.vstack([a, a[:1]])
    return a


def circle_ring(lat, lon, r_km, n=40):
    d = r_km / 6371.0
    b = np.linspace(0, 2 * np.pi, n, endpoint=False)
    la, lo = math.radians(lat), math.radians(lon)
    la2 = np.arcsin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * np.cos(b))
    lo2 = lo + np.arctan2(np.sin(b) * math.sin(d) * math.cos(la),
                          math.cos(d) - math.sin(la) * np.sin(la2))
    a = np.column_stack([np.degrees(lo2), np.degrees(la2)])
    return np.vstack([a, a[:1]])


def _unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.column_stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])


def _lonlat(u):
    u = u / max(np.linalg.norm(u), 1e-12)
    return math.degrees(math.asin(max(-1.0, min(1.0, u[2])))), math.degrees(math.atan2(u[1], u[0]))


def cluster(lat, lon, w, radius_km=CLUSTER_KM):
    """Greedy clustering: the heaviest free event takes all free events within radius_km."""
    U = _unit(lat, lon)
    free = np.ones(len(lat), bool)
    cos_r = math.cos(radius_km / 6371.0)
    groups = []
    for i in np.argsort(-w):
        if not free[i]:
            continue
        idx = np.flatnonzero(free & (U @ U[i] >= cos_r))
        free[idx] = False
        groups.append(idx)
    return U, groups


# ---------- Text helpers ----------
def _short_name(p):
    n = re.sub(r"-\d{4}$", "", str(p.get("eventname") or "").strip())
    if not n or n.lower() == "unknown":
        n = str(p.get("country") or p.get("name") or "").strip()
    return n


def _shorten(text, n):
    if len(text) <= n:
        return text
    cut = text[:n - 1]
    k = cut.rfind(" ")
    if k > n * 0.5:
        cut = cut[:k]
    return cut.rstrip(" ,.-") + "…"


def _day(s):
    return str(s or "")[:10]


def _overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])

def _label_order(evs):
    """Red before orange; within a level the sources (GDACS, UCDP) take turns."""
    out = []
    for red in (True, False):
        a = sorted((e for e in evs if e["src"] == "gdacs" and (e["level"] == "red") == red),
                   key=lambda e: -e["score"])
        b = sorted((e for e in evs if e["src"] != "gdacs" and (e["level"] == "red") == red),
                   key=lambda e: -e["score"])
        while a or b:
            if a:
                out.append(a.pop(0))
            if b:
                out.append(b.pop(0))
    return out

CAT_TITLE = {"flood": "Flood", "drought": "Drought", "fire": "Wildfire", "war": "Armed conflict"}


# ---------- Module ----------
class CatastrophyModule(Module):
    name = "catastrophy"
    title = "Crisis areas"
    order = 8
    reserve_priority = 120
    default_settings = {
        "enabled": True,
        "interval_min": 60,
        "max_age_days": 30,
        "war_min_deaths": 25,
        "opacity": 100,
        "outline_width": 1.2,
        "max_labels": 10,
        "label_len": 34,
        "label_size": 13,
        "click_open": True,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 30)", "type": "int",
         "min": 30, "max": 1440},
        {"key": "max_age_days", "label": "Max. age (days)", "type": "int", "min": 7, "max": 90},
        {"key": "war_min_deaths", "label": "Conflicts: minimum fatalities per country",
         "type": "int", "min": 5, "max": 2000},
        {"key": "opacity", "label": "Opacity (%)", "type": "int", "min": 20, "max": 100},
        {"key": "outline_width", "label": "Outline width", "type": "float",
         "min": 0.5, "max": 4.0},
        {"key": "max_labels", "label": "Max. labels", "type": "int", "min": 0, "max": 30},
        {"key": "label_len", "label": "Characters per label", "type": "int",
         "min": 12, "max": 60},
        {"key": "label_size", "label": "Font size (names)", "type": "int", "min": 8, "max": 30},
        {"key": "click_open", "label": "Click on label opens details", "type": "bool"},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.layout = {}
        self._sig = None

    def settings_changed(self, old, new):
        return self.data is None or any(old.get(k) != new.get(k)
                                        for k in ("enabled", "max_age_days", "war_min_deaths"))

    # ---------- Data ----------
    def fetch(self):
        now = time.time()
        st = self.settings
        days = max(7, min(90, int(st["max_age_days"])))
        min_deaths = max(5, min(2000, int(st["war_min_deaths"])))
        sig = (days, min_deaths)
        if self.data and sig == self._sig and now - self.data["ts"] < MIN_GAP_S:
            return self.data
        prev = self.data["events"] if self.data else []
        errors = []
        try:
            gd = self._gdacs(days)
        except Exception as e:
            errors.append(e)
            print(f"[catastrophy] GDACS error: {e!r} (keeping previous natural events)")
            gd = [ev for ev in prev if ev["src"] == "gdacs"]
        try:
            war = self._ucdp(now, days, min_deaths)
        except Exception as e:
            errors.append(e)
            print(f"[catastrophy] UCDP error: {e!r} (no conflict areas shown)")
            war = []
        if len(errors) == 2:
            raise RuntimeError(f"no source reachable: {errors[0]!r}")
        events = gd + war
        self._sig = sig
        _save_json(CAT_FILE, {"ts": now, "events": [
            {k: v for k, v in ev.items() if k != "rings"} for ev in events]})
        print(f"[catastrophy] {len(gd)} natural events, {len(war)} conflict countries")
        return {"ts": now, "events": events}

    def _gdacs(self, days):
        today = datetime.now(timezone.utc).date()
        frm = (today - timedelta(days=days)).isoformat()
        js = json.loads(_get(GDACS_LIST.format(frm=frm, to=today.isoformat())).decode("utf-8"))
        cand = []
        for f in js.get("features", []):
            p = f.get("properties") or {}
            cat = GDACS_CATS.get(str(p.get("eventtype") or ""))
            lvl = str(p.get("alertlevel", "")).lower()
            if not cat or lvl not in ("orange", "red") or _day(p.get("todate")) < frm:
                continue
            g = f.get("geometry") or {}
            co = g.get("coordinates") if g.get("type") == "Point" else None
            if not co or len(co) < 2:
                continue
            cand.append((p, cat, lvl, co))
        cand.sort(key=lambda c: (c[2] != "red", -float(c[0].get("alertscore") or 0)))
        cand = cand[:MAX_EVENTS]
        cache = _load_json(GEO_FILE) or {}
        new_cache, out = {}, []
        for p, cat, lvl, co in cand:
            key = f"gdacs:{p.get('eventtype')}:{p.get('eventid')}"
            mod = str(p.get("datemodified", ""))
            ent = cache.get(key)
            if ent and ent.get("mod") == mod:
                rings = ent["rings"]
                new_cache[key] = ent
            else:
                rings = ent["rings"] if ent else []
                gurl = (p.get("url") or {}).get("geometry")
                if gurl:
                    try:
                        gj = json.loads(_get(gurl, timeout=40).decode("utf-8"))
                        rings = _rings_from_geojson(gj)
                        new_cache[key] = {"mod": mod, "rings": rings}
                    except Exception as e:
                        print(f"[catastrophy] geometry for {key}: {e!r}")
                        if ent:
                            new_cache[key] = ent
                    time.sleep(0.2)
            name = _short_name(p)
            sev = (p.get("severitydata") or {}).get("severitytext", "")
            info = [[tr("Alert level"), tr("Red") if lvl == "red" else tr("Orange")],
                    [tr("Period"), f"{_day(p.get('fromdate'))} – {_day(p.get('todate'))}"],
                    [tr("Affected area"), str(p.get("country") or "")],
                    [tr("Severity"), str(sev)],
                    [tr("Source"), "GDACS"]]
            out.append({
                "key": key, "src": "gdacs", "cat": cat, "level": lvl, "title": name,
                "lat": float(co[1]), "lon": float(co[0]),
                "score": float(p.get("alertscore") or 0), "info": info,
                "link": str((p.get("url") or {}).get("report") or ""),
                "rings": [_ring_array(r) for r in rings]})
        _save_json(GEO_FILE, new_cache)
        return out

    def _ucdp(self, now, days, min_deaths):
        state = _load_json(UCDP_STATE) or {}
        url = state.get("url")
        due = now - float(state.get("checked", 0)) >= UCDP_CHECK_S
        if not url or not os.path.exists(UCDP_FILE) or due:
            try:
                latest = self._ucdp_latest_url()
            except Exception as e:
                print(f"[catastrophy] UCDP page not reachable: {e!r} (using the local file)")
            else:
                if latest is None:
                    print("[catastrophy] UCDP page has no candidate file link any more")
                    _save_json(UCDP_STATE, {"url": None, "checked": now})
                    return []
                if latest != url or not os.path.exists(UCDP_FILE):
                    print(f"[catastrophy] downloading {latest}")
                    _download(latest, UCDP_FILE)
                url = latest
                _save_json(UCDP_STATE, {"url": url, "checked": now})
        if not url or not os.path.exists(UCDP_FILE):
            return []
        return self._war_events(url, days, min_deaths)

    @staticmethod
    def _ucdp_latest_url():
        page = _get(UCDP_PAGE, timeout=40).decode("utf-8", "replace")
        for h in re.findall(r'href="([^"]+)"', page, re.I):
            full = urllib.parse.urljoin(UCDP_PAGE, h)
            if "/candidateged/" in full.lower() and full.lower().endswith(".csv"):
                return full          # the page lists the newest version first
        return None

    @staticmethod
    def _read_rows():
        rows = []
        csv.field_size_limit(1 << 24)
        with open(UCDP_FILE, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("code_status") != "Clear":
                    continue
                try:
                    best = int(float(r["best"]))
                    prec = int(float(r["where_prec"]))
                    lat, lon = float(r["latitude"]), float(r["longitude"])
                    civ = int(float(r.get("deaths_civilians") or 0))
                except (KeyError, ValueError, TypeError):
                    continue
                end, start = _day(r.get("date_end")), _day(r.get("date_start"))
                if best < 1 or prec > WHERE_PREC_MAX or len(end) != 10:
                    continue
                rows.append((end, start, lat, lon, best, civ,
                             r.get("conflict_name") or "", r.get("country") or ""))
        return rows

    def _war_events(self, url, days, min_deaths):
        rows = self._read_rows()
        if not rows:
            return []
        latest = max(r[0] for r in rows)
        age = (datetime.now(timezone.utc).date() - datetime.strptime(latest, "%Y-%m-%d").date()).days
        if age > UCDP_MAX_STALE_DAYS:
            print(f"[catastrophy] UCDP data is {age} days old, not shown")
            return []
        cutoff = (datetime.strptime(latest, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")
        rows = [r for r in rows if r[0] >= cutoff]
        if not rows:
            return []
        lat = np.array([r[2] for r in rows])
        lon = np.array([r[3] for r in rows])
        w = np.array([r[4] for r in rows], float)
        U, groups = cluster(lat, lon, w)
        m = re.search(r"GEDEvent_v([\d_]+)\.csv", url, re.I)
        ver = ("v" + m.group(1).replace("_", ".")) if m else ""
        by_country = {}
        for idx in groups:
            deaths = int(w[idx].sum())
            if deaths < 3:
                continue
            cen = _lonlat((U[idx] * w[idx][:, None]).sum(axis=0))
            cu = _unit(np.array([cen[0]]), np.array([cen[1]]))[0]
            ang = np.arccos(np.clip(U[idx] @ cu, -1, 1))
            rad = float(min(140.0, max(35.0, ang.max() * 6371.0 + 20.0)))
            cnt = Counter()
            for i in idx:
                cnt[rows[i][7]] += rows[i][4]
            by_country.setdefault(cnt.most_common(1)[0][0], []).append((deaths, cen, rad, idx))
        out = []
        for country, cl in by_country.items():
            ids = np.concatenate([c[3] for c in cl])
            deaths = int(sum(c[0] for c in cl))
            if deaths < min_deaths or not country:
                continue
            civ = sum(rows[i][5] for i in ids)
            confl = Counter()
            for i in ids:
                confl[rows[i][6]] += rows[i][4]
            d0 = min(rows[i][1] or rows[i][0] for i in ids)
            d1 = max(rows[i][0] for i in ids)
            main = max(cl, key=lambda c: c[0])
            info = [[tr("Fatalities (best estimate)"),
                     tr("{n} ({c} civilians)", n=deaths, c=civ)],
                    [tr("Events"), str(len(ids))],
                    [tr("Period"), f"{d0} – {d1}"],
                    [tr("Conflicts"), "; ".join(k for k, _ in confl.most_common(3) if k)],
                    [tr("Data"), tr("UCDP Candidate Events {ver}, up to {date}",
                                    ver=ver, date=latest)],
                    [tr("Note"), tr("Areas are approximations around reported events; "
                                    "fatality figures are estimates.")]]
            out.append({
                "key": f"war:{country}", "src": "ucdp", "cat": "war",
                "level": "red" if deaths >= 6 * min_deaths else "orange",
                "title": country, "lat": main[1][0], "lon": main[1][1],
                "score": float(deaths), "info": info, "link": "https://ucdp.uu.se/",
                "rings": [circle_ring(c[1][0], c[1][1], c[2]) for c in cl]})
        return out

    # ---------- Drawing ----------
    def draw(self, cv, view):
        D = self.data
        if not D or not D["events"]:
            return
        st = self.settings
        op = max(20, min(100, int(st["opacity"]))) / 100.0
        lw = max(1, int(round(float(st["outline_width"]) * cv.scale)))
        layer, d = overlay(cv)
        evs = sorted(D["events"], key=lambda e: (e["level"] == "red", e["score"]))
        jobs = []
        for e in evs:
            col = COLORS[e["cat"]]
            red = e["level"] == "red"
            fa = int(255 * op * (0.42 if red else 0.24))
            ea = int(255 * (0.95 if red else 0.75))
            for ring in e["rings"]:
                for pts in backdrop.ring_polygons(cv, view, ring):
                    if len(pts) >= 3:
                        jobs.append((pts, col, fa, ea, lw * (2 if red else 1)))
        for pts, col, fa, ea, w in jobs:          # pass 1: outline (also hides inner edges)
            d.polygon(pts, fill=col + (ea,))
            d.line(pts + [pts[0]], fill=col + (ea,), width=2 * w)
        for pts, col, fa, ea, w in jobs:          # pass 2: translucent fill
            d.polygon(pts, fill=col + (fa,))
        boxes = self._labels(cv, view, d, evs)
        self.layout[cv.mon_idx] = (time.time(), cv.rect, (cv.sw, cv.sh), boxes)
        if st["show_credit"] and D["events"]:
            if any(e["src"] == "gdacs" for e in D["events"]):
                cv.add_credit(tr("Disasters: GDACS"))
            if any(e["src"] == "ucdp" for e in D["events"]):
                cv.add_credit(tr("Conflicts: UCDP"))
        cv.composite(layer)

    def _labels(self, cv, view, d, evs):
        st = self.settings
        want = int(st["max_labels"])
        font = get_font(float(st["label_size"]) * cv.scale)
        l0, t0, r0, b0 = font.getbbox("Ag")
        th = b0 - t0
        pad = 5 * cv.scale
        gap = 9 * cv.scale
        rise = 6 * cv.scale
        lw = max(1, int(cv.scale))
        img_w, img_h = cv.img.size
        slots = ((1, -1), (1, 1), (-1, -1), (-1, 1))
        boxes, taken, countries = [], [], set()
        for e in _label_order(evs):
            if len(boxes) >= want:
                break
            x, y, z = view.project(e["lon"], e["lat"])
            if float(z) < 0.15:
                continue
            if e["src"] == "ucdp":
                if e["key"] in countries:
                    continue
                countries.add(e["key"])
            X, Y = cv.px(float(x), float(y))
            X, Y = float(X), float(Y)
            text = _shorten(f"{tr(CAT_TITLE[e['cat']])}: {e['title']}", int(st["label_len"]))
            bw = font.getlength(text) + 2 * pad
            bh = th + 2 * pad
            found = None
            for sx, sy in slots:
                bx = X + gap if sx > 0 else X - gap - bw
                by = Y - bh - rise if sy < 0 else Y + rise
                cand = [bx, by, bx + bw, by + bh]
                if cand[0] < 0 or cand[1] < 0 or cand[2] > img_w or cand[3] > img_h:
                    continue
                test = [cand[0] - 3, cand[1] - 3, cand[2] + 3, cand[3] + 3]
                if any(_overlap(test, o) for o in taken) or not cv.box_free(cand):
                    continue
                found = (cand, sx)
                break
            if found is None:
                continue
            box, side = found
            taken.append(box)
            cv.reserve(box)
            col = COLORS[e["cat"]]
            cy = (box[1] + box[3]) / 2
            ex = box[0] if side > 0 else box[2]
            d.line([(X, Y), (ex, cy)], fill=col + (220,), width=lw)
            r = 4 * cv.scale
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=col + (255,), outline=(0, 0, 0, 220))
            d.rounded_rectangle(box, radius=4 * cv.scale, fill=(8, 14, 28, 190),
                                outline=col + (230,), width=lw)
            d.text((box[0] + pad, cy), text, font=font, fill=(255, 255, 255, 255), anchor="lm")
            boxes.append((e["key"], *box))
        return boxes

    def hit(self, x, y):
        entries = list(self.layout.values())
        if not entries:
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


MODULE = CatastrophyModule
