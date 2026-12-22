import json
import os
import sys
import time
import urllib.request

import numpy as np

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay

DATA_FILE = os.path.join(backdrop.APP_DIR, "constellations.lines.json")
DATA_URL = ("https://raw.githubusercontent.com/ofrohn/d3-celestial/"
            "master/data/constellations.lines.json")
UA = "WorldBackdrop/0.1 (desktop wallpaper)"

# IAU code -> display name (English/Latin; German via lang_de.py where translated)
NAMES = {
    "And": "Andromeda", "Ant": "Antlia", "Aps": "Apus", "Aqr": "Aquarius", "Aql": "Eagle",
    "Ara": "Ara", "Ari": "Aries", "Aur": "Auriga", "Boo": "Boötes", "Cae": "Caelum",
    "Cam": "Camelopardalis", "Cnc": "Cancer", "CVn": "Canes Venatici", "CMa": "Great Dog",
    "CMi": "Little Dog", "Cap": "Capricorn", "Car": "Carina", "Cas": "Cassiopeia",
    "Cen": "Centaurus", "Cep": "Cepheus", "Cet": "Cetus", "Cha": "Chamaeleon",
    "Cir": "Circinus", "Col": "Columba", "Com": "Coma Berenices",
    "CrA": "Corona Australis", "CrB": "Corona Borealis", "Crv": "Corvus", "Crt": "Crater",
    "Cru": "Southern Cross", "Cyg": "Swan", "Del": "Delphinus", "Dor": "Dorado",
    "Dra": "Draco", "Equ": "Equuleus", "Eri": "Eridanus", "For": "Fornax", "Gem": "Gemini",
    "Gru": "Grus", "Her": "Hercules", "Hor": "Horologium", "Hya": "Hydra", "Hyi": "Hydrus",
    "Ind": "Indus", "Lac": "Lacerta", "Leo": "Leo", "LMi": "Leo Minor", "Lep": "Lepus",
    "Lib": "Libra", "Lup": "Lupus", "Lyn": "Lynx", "Lyr": "Lyra", "Men": "Mensa",
    "Mic": "Microscopium", "Mon": "Monoceros", "Mus": "Musca", "Nor": "Norma",
    "Oct": "Octans", "Oph": "Ophiuchus", "Ori": "Orion", "Pav": "Pavo", "Peg": "Pegasus",
    "Per": "Perseus", "Phe": "Phoenix", "Pic": "Pictor", "Psc": "Pisces",
    "PsA": "Piscis Austrinus", "Pup": "Puppis", "Pyx": "Pyxis", "Ret": "Reticulum",
    "Sge": "Sagitta", "Sgr": "Sagittarius", "Sco": "Scorpio", "Scl": "Sculptor",
    "Sct": "Scutum", "Ser": "Serpens", "Sex": "Sextans", "Tau": "Taurus",
    "Tel": "Telescopium", "Tri": "Triangulum", "TrA": "Triangulum Australe",
    "Tuc": "Tucana", "UMa": "Great Bear", "UMi": "Little Bear", "Vel": "Vela",
    "Vir": "Virgo", "Vol": "Volans", "Vul": "Vulpecula",
}
ZODIAC = ["Ari", "Tau", "Gem", "Cnc", "Leo", "Vir", "Lib", "Sco", "Sgr", "Cap", "Aqr", "Psc"]
FAMOUS = ["Cru", "Ori", "UMa", "UMi", "Cas", "Cyg", "Lyr", "CMa", "Cen", "Per", "Peg",
          "And", "Aql", "Dra", "Oph"]

# Single bright stars: name -> (RA deg, Dec deg), J2000
STARS = {
    "Sirius": (101.2872, -16.7161), "Polaris": (37.9546, 89.2641),
    "Canopus": (95.9879, -52.6957), "Vega": (279.2347, 38.7837),
    "Betelgeuse": (88.7929, 7.4071), "Rigel": (78.6345, -8.2016),
    "Arcturus": (213.9153, 19.1824), "Alpha Centauri": (219.9021, -60.8340),
}

# Setup dialog structure (field type "multichoice"); star keys carry the prefix "star:"
_REST = sorted((c for c in NAMES if c not in ZODIAC + FAMOUS), key=lambda c: NAMES[c])
GROUPS = [
    ("Zodiac", [(c, NAMES[c]) for c in ZODIAC]),
    ("Famous constellations", [(c, NAMES[c]) for c in FAMOUS]),
    ("Bright stars", [("star:" + n, n) for n in STARS]),
    ("Other constellations", [(c, NAMES[c]) for c in _REST]),
]
PRESETS = [
    ("Zodiac", list(ZODIAC)),
    ("Zodiac + famous", ZODIAC + FAMOUS + ["star:Sirius", "star:Polaris"]),
    ("All", [k for _, items in GROUPS for k, _ in items]),
    ("None", []),
]

PREC_M = 0.012812    # precession in RA, deg/year
PREC_N = 0.005567    # precession in Dec, deg/year


# ---------- Data ----------
def _load_catalog():
    """-> {code: [(ra_deg array, dec_deg array), ...]}"""
    os.makedirs(backdrop.APP_DIR, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(backdrop.__file__))
        bundled = os.path.join(base, "constellations.lines.json")
        if os.path.exists(bundled):
            with open(bundled, "rb") as f:
                raw = f.read()
        else:
            req = urllib.request.Request(DATA_URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
        json.loads(raw.decode("utf-8"))          # validate before saving
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, DATA_FILE)
    with open(DATA_FILE, encoding="utf-8") as f:
        gj = json.load(f)
    cat = {}
    for feat in gj["features"]:
        g = feat["geometry"]
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        parts = []
        for ln in lines:
            a = np.array(ln, float)
            if len(a) >= 2:
                parts.append((a[:, 0] % 360.0, a[:, 1]))
        if parts:
            cat[str(feat["id"])] = parts
    return cat


def gmst_deg(t):
    jd = t / 86400.0 + 2440587.5
    return (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360.0


def to_lonlat(ra, dec, t, gmst):
    """Celestial J2000 -> sub-stellar point (east longitude, latitude) at time t."""
    yrs = (t / 86400.0 + 2440587.5 - 2451545.0) / 365.25
    r = np.radians(ra)
    dd = np.radians(dec)
    ra2 = ra + (PREC_M + PREC_N * np.sin(r) * np.tan(dd)) * yrs
    dec2 = np.clip(dec + PREC_N * np.cos(r) * yrs, -90.0, 90.0)
    lon = (ra2 - gmst + 180.0) % 360.0 - 180.0
    return lon, dec2


def _label_box(x, y, anchor, w, h):
    hx = {"l": 0.0, "m": -w / 2, "r": -w}[anchor[0]]
    vy = {"t": 0.0, "m": -h / 2, "b": -h}[anchor[1]]
    return (x + hx, y + vy, x + hx + w, y + vy + h)


# ---------- Module ----------
class ConstellationModule(Module):
    name = "constellations"
    title = "Constellations"
    order = 32
    reserve_priority = 150          # name labels yield to flights, travel, weather
    default_settings = {
        "enabled": True,
        "interval_min": 10,
        "selection": list(ZODIAC),
        "height_pct": 12,
        "dot_size": 3.0,
        "line_width": 1.2,
        "opacity": 190,
        "show_labels": True,
        "label_size": 13,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 5)", "type": "int",
         "min": 5, "max": 1440},
        {"key": "selection", "label": "Constellations and stars", "type": "multichoice",
         "groups": GROUPS, "presets": PRESETS},
        {"key": "height_pct", "label": "Height above the globe (%)", "type": "int",
         "min": 2, "max": 60},
        {"key": "dot_size", "label": "Star size", "type": "float", "min": 1.0, "max": 10.0},
        {"key": "line_width", "label": "Line width", "type": "float", "min": 0.5, "max": 5.0},
        {"key": "opacity", "label": "Opacity", "type": "int", "min": 20, "max": 255},
        {"key": "show_labels", "label": "Show names", "type": "bool"},
        {"key": "label_size", "label": "Font size (names)", "type": "int",
         "min": 8, "max": 36},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.cat = None

    def settings_changed(self, old, new):
        # Selection and looks are applied at draw time; positions need no new fetch
        return self.data is None or old.get("enabled") != new.get("enabled")

    def fetch(self):
        if self.cat is None:
            self.cat = _load_catalog()
        now = time.time()
        g = gmst_deg(now)
        figs = {cid: [to_lonlat(ra, dec, now, g) for ra, dec in parts]
                for cid, parts in self.cat.items()}
        stars = {}
        for n, (ra, dec) in STARS.items():
            lo, la = to_lonlat(np.array([ra]), np.array([dec]), now, g)
            stars[n] = (float(lo[0]), float(la[0]))
        print(f"[constellations] {len(figs)} figures, GMST {g:.2f} deg")
        return {"t": now, "figs": figs, "stars": stars}

    # --- selection ---
    def _selected(self, D):
        sel = self.settings.get("selection")
        if not isinstance(sel, list):
            sel = ZODIAC
        ids = [c for c in sel if c in D["figs"]]
        sts = [k[5:] for k in sel
               if isinstance(k, str) and k.startswith("star:") and k[5:] in D["stars"]]
        return ids, sts

    @staticmethod
    def _proj(view, lon, lat, R):
        x, y, z = view.unit(lon, lat)
        x = x * R
        y = y * R
        ok = (z > 0) | (np.hypot(x, y) > 1.0)       # front side, or beyond the limb
        return view.cx + view.r * x, view.cy - view.r * y, ok

    # --- drawing ---
    def draw(self, cv, view):
        D = self.data
        if not D:
            return
        st = self.settings
        R = 1.0 + min(0.6, max(0.02, float(st["height_pct"]) / 100.0))
        col = (255, 255, 255, int(min(255, max(20, int(st["opacity"])))))
        lw = max(1, int(round(float(st["line_width"]) * cv.scale)))
        rad = float(st["dot_size"]) * cv.scale
        show_names = bool(st["show_labels"])
        font = get_font(float(st["label_size"]) * cv.scale)
        l0, t0, r0, b0 = font.getbbox("Ag")
        th = b0 - t0
        pad = 3 * cv.scale
        gap = 6 * cv.scale
        stroke = max(1, int(cv.scale))
        img_w, img_h = cv.img.size
        layer, d = overlay(cv)
        ids, star_names = self._selected(D)
        drawn = False

        def put_label(text, cands):
            w = font.getlength(text)
            for x, y, anchor in cands:
                bx = _label_box(x, y, anchor, w, th)
                box = (bx[0] - pad, bx[1] - pad, bx[2] + pad, bx[3] + pad)
                if box[0] < 0 or box[1] < 0 or box[2] > img_w or box[3] > img_h:
                    continue
                if not cv.box_free(box):
                    continue
                cv.reserve(box)
                d.text((x, y), text, font=font, fill=(255, 255, 255, 255), anchor=anchor,
                       stroke_width=stroke, stroke_fill=(0, 0, 0, 220))
                return

        for cid in ids:
            pts = []
            for lon, lat in D["figs"][cid]:
                X, Y, ok = self._proj(view, lon, lat, R)
                for i in range(len(X) - 1):
                    if ok[i] and ok[i + 1]:
                        d.line(cv.points(X[i:i + 2], Y[i:i + 2]), fill=col, width=lw)
                        drawn = True
                if ok.any():
                    PX, PY = cv.px(X[ok], Y[ok])
                    pts.extend(zip(PX.tolist(), PY.tolist()))
            for u, v in {(round(u, 1), round(v, 1)) for u, v in pts}:
                d.ellipse([u - rad, v - rad, u + rad, v + rad], fill=col)
            if show_names and len(pts) >= 2 and cid in NAMES:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                put_label(tr(NAMES[cid]), [
                    (cx, max(ys) + gap + rad, "mt"), (cx, min(ys) - gap - rad, "mb"),
                    (max(xs) + gap + rad, cy, "lm"), (min(xs) - gap - rad, cy, "rm")])

        for sname in star_names:
            lon, lat = D["stars"][sname]
            X, Y, ok = self._proj(view, np.array([lon]), np.array([lat]), R)
            if not bool(ok[0]):
                continue
            PX, PY = cv.px(X, Y)
            u, v = float(PX[0]), float(PY[0])
            r2 = rad * 1.5
            d.ellipse([u - r2, v - r2, u + r2, v + r2], fill=col)
            drawn = True
            if show_names:
                put_label(tr(sname), [(u + r2 + gap, v, "lm"), (u - r2 - gap, v, "rm"),
                                      (u, v + r2 + gap, "mt"), (u, v - r2 - gap, "mb")])
        if st["show_credit"] and drawn:
            cv.add_credit(tr("Constellation lines: d3-celestial"))
        cv.composite(layer)


MODULE = ConstellationModule
