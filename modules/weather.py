import json
import math
import urllib.request

from i18n import place_name, tr
from module_api import Module, get_font, overlay

CITY_DATA = """
London;51.51;-0.13
Paris;48.86;2.35
Berlin;52.52;13.40
Madrid;40.42;-3.70
Rom;41.90;12.50
Moskau;55.76;37.62
Istanbul;41.01;28.98
Kairo;30.04;31.24
New York;40.71;-74.01
Los Angeles;34.05;-118.24
Mexiko-Stadt;19.43;-99.13
Sao Paulo;-23.55;-46.63
Buenos Aires;-34.60;-58.38
Tokio;35.68;139.69
Peking;39.90;116.41
Shanghai;31.23;121.47
Delhi;28.61;77.21
Mumbai;19.08;72.88
Dubai;25.20;55.27
Singapur;1.35;103.82
Sydney;-33.87;151.21
Lagos;6.52;3.38
Johannesburg;-26.20;28.05
Nairobi;-1.29;36.82
Reykjavik;64.15;-21.94
Stockholm;59.33;18.07
Warschau;52.23;21.01
Athen;37.98;23.73
Lissabon;38.72;-9.14
Dublin;53.35;-6.26
Helsinki;60.17;24.94
Kiew;50.45;30.52
Chicago;41.88;-87.63
Toronto;43.65;-79.38
Vancouver;49.28;-123.12
Miami;25.76;-80.19
Denver;39.74;-104.99
Anchorage;61.22;-149.90
Havanna;23.11;-82.37
Bogota;4.71;-74.07
Lima;-12.05;-77.04
Santiago;-33.45;-70.67
Rio de Janeiro;-22.91;-43.17
Manaus;-3.12;-60.02
Caracas;10.48;-66.90
La Paz;-16.50;-68.15
Quito;-0.18;-78.47
Punta Arenas;-53.16;-70.91
Nuuk;64.18;-51.72
Whitehorse;60.72;-135.06
Winnipeg;49.90;-97.14
Halifax;44.65;-63.57
Seattle;47.61;-122.33
Phoenix;33.45;-112.07
Houston;29.76;-95.37
Atlanta;33.75;-84.39
Panama-Stadt;8.98;-79.52
Montevideo;-34.90;-56.19
Brasilia;-15.79;-47.88
Honolulu;21.31;-157.86
Auckland;-36.85;174.76
Perth;-31.95;115.86
Melbourne;-37.81;144.96
Brisbane;-27.47;153.03
Darwin;-12.46;130.84
Alice Springs;-23.70;133.88
Port Moresby;-9.44;147.18
Suva;-18.14;178.44
Jakarta;-6.21;106.85
Bangkok;13.76;100.50
Manila;14.60;120.98
Hanoi;21.03;105.85
Seoul;37.57;126.98
Hongkong;22.32;114.17
Sapporo;43.06;141.35
Ulaanbaatar;47.89;106.91
Chengdu;30.57;104.07
Lhasa;29.65;91.12
Urumqi;43.83;87.62
Taschkent;41.30;69.24
Almaty;43.24;76.89
Nowosibirsk;55.03;82.92
Jekaterinburg;56.84;60.60
Jakutsk;62.03;129.73
Wladiwostok;43.12;131.89
Kathmandu;27.72;85.32
Colombo;6.93;79.86
Dhaka;23.81;90.41
Karatschi;24.86;67.01
Kabul;34.53;69.17
Teheran;35.69;51.39
Bagdad;33.31;44.36
Riad;24.71;46.68
Tel Aviv;32.08;34.78
Bukarest;44.43;26.10
Murmansk;68.97;33.08
Longyearbyen;78.22;15.65
Casablanca;33.57;-7.59
Algier;36.75;3.06
Tunis;36.81;10.18
Dakar;14.72;-17.47
Accra;5.60;-0.19
Khartum;15.50;32.56
Addis Abeba;9.03;38.74
Kinshasa;-4.44;15.27
Luanda;-8.84;13.23
Daressalam;-6.79;39.21
Kapstadt;-33.92;18.42
Windhuk;-22.56;17.08
Maputo;-25.97;32.57
Antananarivo;-18.88;47.51
Bamako;12.64;-8.00
McMurdo;-77.85;166.67
"""

CITIES = []
for _line in CITY_DATA.strip().splitlines():
    _n, _a, _b = _line.split(";")
    CITIES.append((_n, float(_a), float(_b)))

API = "https://api.open-meteo.com/v1/forecast"
CHUNK = 100


def icon_kind(code):
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "partly"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 97, 99):
        return "thunder"
    return "cloud"


def temp_color(t):
    if t <= 0:
        return (170, 215, 255, 255)
    if t < 15:
        return (255, 255, 255, 255)
    if t < 28:
        return (255, 236, 160, 255)
    return (255, 170, 90, 255)


# ---------- Icons ----------
def _sun(d, cx, cy, r, rays=True):
    col = (255, 206, 64, 255)
    if rays:
        w = max(1, int(r * 0.3))
        for k in range(8):
            a = k * math.pi / 4
            ca, sa = math.cos(a), math.sin(a)
            d.line([cx + ca * r * 1.4, cy + sa * r * 1.4,
                    cx + ca * r * 1.9, cy + sa * r * 1.9], fill=col, width=w)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)


def _moon(d, cx, cy, r):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(232, 232, 214, 255))
    for dx, dy, k in ((-0.3, -0.2, 0.22), (0.25, 0.15, 0.28), (-0.05, 0.4, 0.15)):
        rr = r * k
        x, y = cx + dx * r, cy + dy * r
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(190, 190, 172, 255))


def _cloud(d, cx, cy, w, fill=(238, 243, 252, 255)):
    for dx, dy, r in ((-0.22, 0.02, 0.20), (0.02, -0.10, 0.26), (0.26, 0.04, 0.18)):
        d.ellipse([cx + (dx - r) * w, cy + (dy - r) * w,
                   cx + (dx + r) * w, cy + (dy + r) * w], fill=fill)
    d.rounded_rectangle([cx - 0.40 * w, cy, cx + 0.44 * w, cy + 0.22 * w],
                        radius=0.10 * w, fill=fill)


def _cloud_sh(d, cx, cy, w):
    o = max(1.0, w * 0.04)
    _cloud(d, cx + o, cy + o, w, fill=(0, 0, 0, 70))
    _cloud(d, cx, cy, w)


def draw_icon(d, kind, night, cx, cy, s):
    if kind == "clear":
        if night:
            _moon(d, cx, cy, 0.30 * s)
        else:
            _sun(d, cx, cy, 0.24 * s)
        return
    if kind == "partly":
        if night:
            _moon(d, cx + 0.15 * s, cy - 0.15 * s, 0.22 * s)
        else:
            _sun(d, cx + 0.15 * s, cy - 0.15 * s, 0.17 * s)
        _cloud_sh(d, cx - 0.03 * s, cy + 0.10 * s, 0.85 * s)
        return
    if kind == "cloud":
        _cloud_sh(d, cx, cy + 0.02 * s, s)
        return
    w = 0.95 * s
    ccy = cy - 0.12 * s
    _cloud_sh(d, cx, ccy, w)
    y0 = ccy + 0.27 * w
    lw = max(1, int(0.07 * s))
    if kind == "rain":
        for dx in (-0.22, 0.0, 0.22):
            x = cx + dx * s
            d.line([x, y0, x - 0.06 * s, y0 + 0.22 * s], fill=(110, 170, 255, 255), width=lw)
    elif kind == "snow":
        r = 0.045 * s
        for dx, dy in ((-0.22, 0.05), (0.0, 0.2), (0.22, 0.05), (-0.1, 0.3), (0.12, 0.3)):
            x, y = cx + dx * s, y0 + dy * s
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
    elif kind == "thunder":
        pts = [(0.06, 0.0), (-0.12, 0.28), (0.0, 0.28), (-0.08, 0.54), (0.16, 0.20),
               (0.04, 0.20), (0.12, 0.0)]
        d.polygon([(cx + px * s, y0 - 0.02 * s + py * s) for px, py in pts],
                  fill=(255, 214, 70, 255))
    elif kind == "fog":
        for i in range(3):
            y = y0 + 0.02 * s + i * 0.12 * s
            d.line([cx - (0.38 - 0.05 * i) * s, y, cx + (0.38 - 0.05 * i) * s, y],
                   fill=(200, 210, 225, 255), width=lw)


# ---------- Module ----------
class WeatherModule(Module):
    name = "weather"
    title = "Weather"
    order = 30
    default_settings = {
        "enabled": True,
        "interval_min": 60,
        "max_places": 45,
        "min_dist": 62,
        "icon_size": 30,
        "font_size": 15,
        "show_temp": True,
        "show_names": True,
        "name_size": 13,
        "show_credit": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 15)", "type": "int",
         "min": 15, "max": 1440},
        {"key": "max_places", "label": "Max. places at once", "type": "int",
         "min": 5, "max": 120},
        {"key": "min_dist", "label": "Minimum distance (design pixels)", "type": "int",
         "min": 20, "max": 200},
        {"key": "icon_size", "label": "Icon size", "type": "int", "min": 14, "max": 80},
        {"key": "font_size", "label": "Font size", "type": "int", "min": 8, "max": 40},
        {"key": "show_temp", "label": "Show temperature", "type": "bool"},
        {"key": "show_names", "label": "Show city names", "type": "bool"},
        {"key": "name_size", "label": "Font size (names)", "type": "int",
         "min": 8, "max": 36},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
    ]

    def settings_changed(self, old, new):
        # Only "enabled" affects the fetch; purely visual changes save API calls
        return self.data is None or old.get("enabled") != new.get("enabled")

    def fetch(self):
        out = []
        for i in range(0, len(CITIES), CHUNK):
            part = CITIES[i:i + CHUNK]
            lats = ",".join(f"{c[1]:.2f}" for c in part)
            lons = ",".join(f"{c[2]:.2f}" for c in part)
            url = (f"{API}?latitude={lats}&longitude={lons}"
                   "&current=temperature_2m,weather_code,is_day")
            req = urllib.request.Request(url, headers={"User-Agent": "WorldBackdrop/0.1"})
            with urllib.request.urlopen(req, timeout=25) as r:
                js = json.loads(r.read().decode("utf-8"))
            if isinstance(js, dict):
                js = [js]
            if len(js) != len(part):
                raise ValueError(f"Response contains {len(js)} instead of {len(part)} places")
            for (name, lat, lon), item in zip(part, js):
                cur = item["current"]
                out.append({"name": name, "lat": lat, "lon": lon,
                            "t": cur["temperature_2m"], "code": int(cur["weather_code"]),
                            "is_day": int(cur.get("is_day", 1))})
        print(f"[weather] {len(out)} places loaded")
        return out

    def draw(self, cv, view):
        if not self.data:
            return
        st = self.settings
        layer, d = overlay(cv)
        s = float(st["icon_size"]) * cv.scale
        font = get_font(float(st["font_size"]) * cv.scale)
        nfont = get_font(float(st["name_size"]) * cv.scale)
        md2 = float(st["min_dist"]) ** 2
        show_names = bool(st["show_names"])
        pad = 4 * cv.scale
        chosen, boxes = [], []
        for c in self.data:
            x, y, z = view.project(c["lon"], c["lat"])
            if z < 0.2:
                continue
            x, y = float(x), float(y)
            if any((x - a) ** 2 + (y - b) ** 2 < md2 for a, b, _, _ in chosen):
                continue
            X, Y = cv.px(x, y)
            X, Y = float(X), float(Y)
            right = X + 0.55 * s
            if show_names:
                right = X + 0.62 * s + nfont.getlength(place_name(c["name"]))
            bottom = Y + 0.55 * s
            if st["show_temp"]:
                bottom = Y + 0.5 * s + float(st["font_size"]) * cv.scale * 1.3
            box = (X - 0.55 * s - pad, Y - 0.55 * s - pad, right + pad, bottom + pad)
            if any(not (box[2] <= b[0] or b[2] <= box[0] or
                        box[3] <= b[1] or b[3] <= box[1]) for b in boxes):
                continue
            if not cv.box_free(box):
                continue
            chosen.append((x, y, X, Y))
            boxes.append(box)
            cv.reserve(box)
            chosen[-1] = (x, y, c, (X, Y))
            if len(chosen) >= int(st["max_places"]):
                break
        stroke = max(1, int(cv.scale * 1.5))
        for x, y, c, (X, Y) in chosen:
            draw_icon(d, icon_kind(c["code"]), not c["is_day"], X, Y, s)
            if st["show_temp"]:
                d.text((X, Y + 0.50 * s), f"{int(round(c['t']))}°", font=font,
                       fill=temp_color(c["t"]), anchor="ma",
                       stroke_width=stroke, stroke_fill=(0, 0, 0, 210))
            if show_names:
                d.text((X + 0.62 * s, Y), place_name(c["name"]), font=nfont,
                       fill=(255, 255, 255, 255), anchor="lm",
                       stroke_width=stroke, stroke_fill=(0, 0, 0, 230))
        if st["show_credit"]:
            cv.add_credit(tr("Weather data: Open-Meteo.com"))
        cv.composite(layer)


MODULE = WeatherModule
