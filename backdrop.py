import ctypes, json, math, os, shutil, sys, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import time

APP_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "WorldBackdrop")
LAND_FILE = os.path.join(APP_DIR, "ne_110m_land.geojson")
LAND_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
            "master/geojson/ne_110m_land.geojson")
OUT_FILE = os.path.join(APP_DIR, "backdrop.png")

DESIGN_W, DESIGN_H = 1920, 1080
CREDIT_Y = 1026   # design coordinates; keeps the credit line clear of the taskbar
SS = 2  # supersampling factor

COL_SPACE = (5, 8, 20)
COL_OCEAN = (12, 34, 72)
COL_LAND = (52, 98, 76)
COL_LAND_EDGE = (104, 152, 124)
COL_GLOW = (70, 130, 220)

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
RDW_INVALIDATE, RDW_ERASE, RDW_ALLCHILDREN, RDW_UPDATENOW = 0x1, 0x4, 0x80, 0x100
WM_SETTINGCHANGE, SPI_SETDESKWALLPAPER = 0x001A, 0x0014

def repaint_desktop_icons():
    """Ask every desktop list view (Windows or WinRust) to repaint itself."""
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    buf = ctypes.create_unicode_buffer(256)
    found = []

    def cls(h):
        user32.GetClassNameW(h, buf, 256)
        return buf.value

    def child_cb(h, _):
        if cls(h) == "SysListView32":
            found.append(h)
        return True

    def top_cb(h, _):
        if cls(h) in ("Progman", "WorkerW"):
            user32.EnumChildWindows(h, WNDENUMPROC(child_cb), 0)
        return True

    user32.EnumWindows(WNDENUMPROC(top_cb), 0)
    flags = RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW
    for lv in found:
        user32.InvalidateRect(lv, None, True)
        user32.RedrawWindow(lv, None, None, flags)
    return len(found)


# ---------- Screen ----------
def get_primary_resolution():
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        u = ctypes.windll.user32
        return u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


def get_monitor_rects():
    try:
        from click_watcher import monitor_rects
        rects = monitor_rects()
    except Exception:
        return []
    rects.sort(key=lambda r: (r[0] != 0 or r[1] != 0, r[0], r[1]))   # primary monitor first
    return rects


def compose_span(images, rects):
    left = min(r[0] for r in rects)
    top = min(r[1] for r in rects)
    right = max(r[2] for r in rects)
    bottom = max(r[3] for r in rects)
    canvas = Image.new("RGB", (right - left, bottom - top), COL_SPACE)
    for img, r in zip(images, rects):
        canvas.paste(img, (r[0] - left, r[1] - top))
    return canvas


def _apply_style(span):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop", 0,
                        winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        try:
            cur = winreg.QueryValueEx(k, "WallpaperStyle")[0]
        except OSError:
            cur = ""
        want = "22" if span else ("10" if cur == "22" else cur or "10")
        if want != cur:
            winreg.SetValueEx(k, "WallpaperStyle", 0, winreg.REG_SZ, want)
            winreg.SetValueEx(k, "TileWallpaper", 0, winreg.REG_SZ, "0")


def set_wallpaper(path, span=None):
    if span is not None:
        _apply_style(span)
    SPI_SETDESKWALLPAPER, UPDATE = 20, 0x01 | 0x02
    ok = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER, 0, os.path.abspath(path), UPDATE)
    if not ok:
        raise ctypes.WinError()
    time.sleep(0.30)
    repaint_desktop_icons()   # new: WinRust does not do this by itself


# ---------- Data ----------
def load_land():
    os.makedirs(APP_DIR, exist_ok=True)
    if not os.path.exists(LAND_FILE):
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
        bundled = os.path.join(base, "ne_110m_land.geojson")      # shipped inside the EXE
        if os.path.exists(bundled):
            shutil.copyfile(bundled, LAND_FILE)
        else:
            urllib.request.urlretrieve(LAND_URL, LAND_FILE)
    with open(LAND_FILE, encoding="utf-8") as f:
        gj = json.load(f)
    polys = []  # list of polygons; polygon = [outer ring, hole 1, ...]
    for feat in gj["features"]:
        g = feat["geometry"]
        if g["type"] == "Polygon":
            polys.append([np.array(r, float)[:, :2] for r in g["coordinates"]])
        elif g["type"] == "MultiPolygon":
            for p in g["coordinates"]:
                polys.append([np.array(r, float)[:, :2] for r in p])
    return polys


def densify(ring, step=2.0):
    out = []
    for a, b in zip(ring[:-1], ring[1:]):
        n = max(1, int(math.ceil(max(abs(b[0]-a[0]), abs(b[1]-a[1])) / step)))
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        out.append(a + (b - a) * t)
    out.append(ring[-1:])
    return np.vstack(out)


# ---------- View / projection ----------
class View:
    """Orthographic view in design coordinates (1920x1080)."""
    def __init__(self, lon0=0.0, lat0=0.0, cx=960, cy=540, radius=470):
        self.lon0, self.lat0 = lon0, lat0
        self.cx, self.cy, self.r = cx, cy, radius

    def unit(self, lon, lat):
        """Like project, but unit coordinates (x, y, z) without scaling."""
        lon = np.asarray(lon, float); lat = np.asarray(lat, float)
        lam = np.radians(lon - self.lon0); phi = np.radians(lat)
        p0 = math.radians(self.lat0)
        x = np.cos(phi) * np.sin(lam)
        y = math.cos(p0) * np.sin(phi) - math.sin(p0) * np.cos(phi) * np.cos(lam)
        z = math.sin(p0) * np.sin(phi) + math.cos(p0) * np.cos(phi) * np.cos(lam)
        return x, y, z

    def project(self, lon, lat):
        """-> x, y (design coordinates), z (> 0 = front side)"""
        lon = np.asarray(lon, float); lat = np.asarray(lat, float)
        lam = np.radians(lon - self.lon0); phi = np.radians(lat)
        p0 = math.radians(self.lat0)
        x = np.cos(phi) * np.sin(lam)
        y = math.cos(p0) * np.sin(phi) - math.sin(p0) * np.cos(phi) * np.cos(lam)
        z = math.sin(p0) * np.sin(phi) + math.cos(p0) * np.cos(phi) * np.cos(lam)
        return self.cx + self.r * x, self.cy - self.r * y, z

    def project_clamped(self, lon, lat):
        """Back-side points are pushed onto the horizon edge (legacy helper; filled areas now use ring_polygons)."""
        lon = np.asarray(lon, float); lat = np.asarray(lat, float)
        lam = np.radians(lon - self.lon0); phi = np.radians(lat)
        p0 = math.radians(self.lat0)
        x = np.cos(phi) * np.sin(lam)
        y = math.cos(p0) * np.sin(phi) - math.sin(p0) * np.cos(phi) * np.cos(lam)
        z = math.sin(p0) * np.sin(phi) + math.cos(p0) * np.cos(phi) * np.cos(lam)
        n = np.hypot(x, y)
        back = (z < 0) & (n > 1e-9)
        x = np.where(back, x / np.where(n > 0, n, 1), x)
        y = np.where(back, y / np.where(n > 0, n, 1), y)
        return self.cx + self.r * x, self.cy - self.r * y


# ---------- Render context ----------
class Canvas:
    def __init__(self, screen_w, screen_h):
        self.sw, self.sh = screen_w, screen_h
        if screen_w / screen_h >= 16 / 9:
            bh = screen_h; bw = round(bh * 16 / 9)
        else:
            bw = screen_w; bh = round(bw * 9 / 16)
        self.ox, self.oy = (screen_w - bw) // 2, (screen_h - bh) // 2
        self.scale = bw / DESIGN_W * SS
        self.img = Image.new("RGBA", (screen_w * SS, screen_h * SS), COL_SPACE + (255,))
        self.draw = ImageDraw.Draw(self.img)
        self.mon_idx = 0
        self.rect = (0, 0, screen_w, screen_h)
        self.reserved = []     # label boxes (supersampled pixels) already claimed by modules
        self.credits = []      # credit lines collected from the modules

    def px(self, x, y):
        """Design coordinates -> pixels in the supersampled image."""
        return ((np.asarray(x) * self.scale + self.ox * SS),
                (np.asarray(y) * self.scale + self.oy * SS))

    def points(self, x, y):
        X, Y = self.px(x, y)
        return list(zip(X.tolist(), Y.tolist()))

    def box_free(self, box, pad=3.0):
        """True if box (x0, y0, x1, y1 in supersampled pixels) overlaps no reserved box."""
        x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
        return not any(not (x1 < b[0] or b[2] < x0 or y1 < b[1] or b[3] < y0)
                       for b in self.reserved)

    def reserve(self, box):
        self.reserved.append(tuple(box))

    def add_credit(self, text):
        if text not in self.credits:
            self.credits.append(text)

    def new_layer(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def composite(self, layer):
        self.img = Image.alpha_composite(self.img, layer)
        self.draw = ImageDraw.Draw(self.img)

    def finish(self):
        return self.img.resize((self.sw, self.sh), Image.Resampling.LANCZOS).convert("RGB")


# ---------- Drawing ----------
def draw_stars(cv, seed=42, density=1 / 3500):
    rng = np.random.default_rng(seed)  # fixed seed -> the stars stay the same
    n = int(cv.sw * cv.sh * density)
    xs = rng.uniform(0, cv.sw * SS, n); ys = rng.uniform(0, cv.sh * SS, n)
    br = rng.uniform(70, 230, n); sz = rng.choice([1, 1, 1, 2, 2, 3], n) * SS / 2
    for x, y, b, s in zip(xs, ys, br, sz):
        c = int(b)
        cv.draw.ellipse([x - s, y - s, x + s, y + s], fill=(c, c, min(255, c + 20), 255))


def ring_polygons(cv, view, ring, arc_step=2.0):
    """Clip a land ring to the visible hemisphere.

    Returns a list of polygons (canvas pixels). Parts of the ring that leave the
    visible hemisphere are closed along the horizon circle.
    """
    lon, lat = densify(ring).T
    x, y, z = view.unit(lon, lat)
    z = np.where(np.abs(z) < 1e-9, 0.0, z)
    inside = z >= 0
    if not inside.any():
        return []
    if inside.all():
        return [cv.points(view.cx + view.r * x, view.cy - view.r * y)]
    sgn = 1 if float(np.sum(lon * np.roll(lat, -1) - np.roll(lon, -1) * lat)) >= 0 else -1
    two_pi = 2 * math.pi
    n = len(x)
    seq = []
    for i in range(n):
        j = (i + 1) % n
        if inside[i]:
            seq.append((0, float(x[i]), float(y[i])))
        if inside[i] != inside[j]:
            t = float(z[i] / (z[i] - z[j]))
            px = float(x[i] + t * (x[j] - x[i]))
            py = float(y[i] + t * (y[j] - y[i]))
            h = math.hypot(px, py) or 1.0
            seq.append((1 if inside[i] else 2, px / h, py / h))
    start = next((k for k, e in enumerate(seq) if e[0] == 2), None)
    if start is None:
        return []
    seq = seq[start:] + seq[:start]
    frags, cur = [], None
    for kind, px, py in seq:
        if kind == 2:
            cur = [(px, py)]
        elif cur is not None:
            cur.append((px, py))
            if kind == 1:
                frags.append({"pts": cur,
                              "ea": math.atan2(cur[0][1], cur[0][0]),
                              "xa": math.atan2(py, px)})
                cur = None
    if not frags:
        return []
    used = [False] * len(frags)
    result = []
    for s0 in range(len(frags)):
        if used[s0]:
            continue
        poly, k = [], s0
        while not used[k]:
            used[k] = True
            poly.extend(frags[k]["pts"])
            xa = frags[k]["xa"]
            best = None
            for j, f in enumerate(frags):
                dd = ((f["ea"] - xa) * sgn) % two_pi
                if dd > two_pi - 1e-9:
                    dd = 0.0
                if best is None or dd < best[0]:
                    best = (dd, j)

            if best is None:      # cannot happen (frags is not empty); keeps the type checker happy
                break
            dd, j = best
            steps = max(1, int(math.degrees(dd) / arc_step))
            for s in range(1, steps):
                a = xa + sgn * dd * s / steps
                poly.append((math.cos(a), math.sin(a)))
            k = j
        if len(poly) >= 3:
            X = np.array([view.cx + view.r * px for px, _ in poly])
            Y = np.array([view.cy - view.r * py for _, py in poly])
            result.append(cv.points(X, Y))
    return result


def draw_globe(cv, view, land):
    # Glow
    glow = cv.new_layer(); gd = ImageDraw.Draw(glow)
    gx, gy = cv.px(view.cx, view.cy); gr = view.r * cv.scale
    for k, a in ((1.09, 20), (1.05, 38), (1.025, 64)):
        gd.ellipse([gx - gr * k, gy - gr * k, gx + gr * k, gy + gr * k], fill=COL_GLOW + (a,))
    glow = glow.filter(ImageFilter.GaussianBlur(12 * SS))
    cv.composite(glow)

    d = cv.draw
    d.ellipse([gx - gr, gy - gr, gx + gr, gy + gr], fill=COL_OCEAN + (255,))

    # Land (clipped to the globe)
    layer = cv.new_layer(); ld = ImageDraw.Draw(layer)
    for poly in land:
        for i, ring in enumerate(poly):
            for pts in ring_polygons(cv, view, ring):
                if len(pts) < 3:
                    continue
                if i == 0:
                    ld.polygon(pts, fill=COL_LAND + (255,), outline=COL_LAND_EDGE + (255,))
                else:
                    ld.polygon(pts, fill=COL_OCEAN + (255,))
    cv.composite(layer)

    # Rim
    cv.draw.ellipse([gx - gr, gy - gr, gx + gr, gy + gr],
                    outline=COL_GLOW + (200,), width=max(1, int(1.5 * SS)))


def draw_credits(cv):
    """One combined credit line at the bottom, above the taskbar."""
    if not cv.credits:
        return
    from module_api import get_font
    layer = cv.new_layer()
    d = ImageDraw.Draw(layer)
    X, Y = cv.px(960, CREDIT_Y)
    d.text((float(X), float(Y)), "  ·  ".join(cv.credits), font=get_font(11 * cv.scale),
           fill=(150, 165, 190, 210), anchor="mb")
    cv.composite(layer)


def render(view=None, land=None, size=None, modules=(), mon_idx=0, rect=None):
    import traceback
    w, h = size or get_primary_resolution()
    cv = Canvas(w, h)
    cv.mon_idx = mon_idx
    cv.rect = rect or (0, 0, w, h)
    view = view or View(lon0=0.0)
    land = land if land is not None else load_land()
    draw_stars(cv, seed=42 + mon_idx)
    draw_globe(cv, view, land)
    # pre-pass: modules with a small reserve_priority claim label space first
    for m in sorted(modules, key=lambda m: m.reserve_priority):
        try:
            m.reserve(cv, view)
        except Exception:
            print(f"[{m.name}] reserve error:")
            traceback.print_exc()
    for m in sorted(modules, key=lambda m: m.order):
        try:
            m.draw(cv, view)
        except Exception:
            print(f"[{m.name}] draw error:")
            traceback.print_exc()
    draw_credits(cv)
    return cv.finish()


def main():
    os.makedirs(APP_DIR, exist_ok=True)
    img = render()
    img.save(OUT_FILE)
    print("Saved:", OUT_FILE, img.size)
    if "--no-set" not in sys.argv:
        set_wallpaper(OUT_FILE)


if __name__ == "__main__":
    main()