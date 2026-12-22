import hashlib
import html
import json
import math
import os
import re
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime

import backdrop
from i18n import tr
from module_api import Module, get_font, overlay

NEWS_FILE = os.path.join(backdrop.APP_DIR, "news_items.json")
FEEDS_FILE = os.path.join(backdrop.APP_DIR, "news_feeds.json")
MIN_GAP_S = 30 * 60
MIN_SEP_DEG = 9.0
UA = "WorldBackdrop/0.1 (desktop wallpaper; RSS reader)"
LANG_COL = {"en": (255, 196, 80), "de": (120, 200, 255)}

REGION_CENTER = {
    "africa": ("Afrika", "Africa", 2.0, 20.0),
    "asia": ("Asien", "Asia", 30.0, 95.0),
    "australia": ("Australien", "Australia", -25.0, 134.0),
    "europe": ("Europa", "Europe", 50.0, 12.0),
    "latin_america": ("Lateinamerika", "Latin America", -12.0, -60.0),
    "middle_east": ("Naher Osten", "Middle East", 29.0, 44.0),
    "us_and_canada": ("Nordamerika", "North America", 42.0, -98.0),
}

DEFAULT_FEEDS = [
    {"name": "BBC News", "lang": "en", "region": None, "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "africa", "url": "https://feeds.bbci.co.uk/news/world/africa/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "asia", "url": "https://feeds.bbci.co.uk/news/world/asia/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "australia", "url": "https://feeds.bbci.co.uk/news/world/australia/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "europe", "url": "https://feeds.bbci.co.uk/news/world/europe/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "latin_america", "url": "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "middle_east", "url": "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"},
    {"name": "BBC News", "lang": "en", "region": "us_and_canada", "url": "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"},
    {"name": "Deutsche Welle", "lang": "en", "region": None, "url": "https://rss.dw.com/rdf/rss-en-all"},
    {"name": "Deutsche Welle", "lang": "en", "region": "africa", "url": "https://rss.dw.com/rdf/rss-en-africa"},
    {"name": "Deutsche Welle", "lang": "en", "region": "asia", "url": "https://rss.dw.com/rdf/rss-en-asia"},
    {"name": "Deutsche Welle", "lang": "de", "region": None, "url": "https://rss.dw.com/xml/rss-de-all"},
    {"name": "Deutsche Welle", "lang": "de", "region": None, "url": "https://rss.dw.com/xml/rss-de-news"},
]

GAZETTEER = """
Germany|Deutschland|51.2|10.4|Berlin,Bundestag
France|Frankreich|46.6|2.4|Paris,French
United Kingdom|Großbritannien|54.0|-2.5|UK,Britain,British,London,England,Scotland,Vereinigtes Königreich
Ireland|Irland|53.3|-8.0|Dublin,Irish
Spain|Spanien|40.2|-3.7|Madrid,Spanish
Portugal|Portugal|39.6|-8.0|Lisbon,Lissabon
Italy|Italien|42.8|12.5|Rome,Rom,Italian
Switzerland|Schweiz|46.8|8.2|Swiss
Austria|Österreich|47.5|14.5|Vienna,Wien,Austrian
Netherlands|Niederlande|52.2|5.3|Dutch,Amsterdam,The Hague,Den Haag
Belgium|Belgien|50.6|4.7|Brussels,Brüssel,Belgian,EU,European Union,Europäische Union
Denmark|Dänemark|56.0|10.0|Copenhagen,Kopenhagen,Danish
Norway|Norwegen|61.0|9.0|Oslo,Norwegian
Sweden|Schweden|62.0|15.0|Stockholm,Swedish
Finland|Finnland|64.0|26.0|Helsinki,Finnish
Iceland|Island|64.9|-18.5|Reykjavik
Poland|Polen|52.0|19.4|Warsaw,Warschau,Polish
Czech Republic|Tschechien|49.8|15.5|Prague,Prag,Czech
Slovakia|Slowakei|48.7|19.5|Bratislava
Hungary|Ungarn|47.2|19.5|Budapest,Hungarian
Romania|Rumänien|45.9|25.0|Bucharest,Bukarest
Bulgaria|Bulgarien|42.7|25.5|Bulgarian
Greece|Griechenland|39.0|22.0|Athens,Athen,Greek
Serbia|Serbien|44.0|21.0|Belgrade,Belgrad,Serbian
Croatia|Kroatien|45.1|15.2|Zagreb,Croatian
Bosnia|Bosnien|44.0|17.8|Sarajevo
Albania|Albanien|41.1|20.0|Tirana
Ukraine|Ukraine|49.0|31.4|Kyiv,Kiew,Ukrainian,Odesa,Kharkiv,Charkiw
Belarus|Belarus|53.7|28.0|Minsk,Weißrussland
Russia|Russland|58.0|60.0|Moscow,Moskau,Kremlin,Russian,Putin
Turkey|Türkei|39.0|35.0|Ankara,Istanbul,Turkish,Türkiye
Cyprus|Zypern|35.0|33.2|Nicosia
Armenia|Armenien|40.2|45.0|Yerevan
Azerbaijan|Aserbaidschan|40.4|47.7|Baku
Kazakhstan|Kasachstan|48.0|67.0|Astana
Uzbekistan|Usbekistan|41.4|64.6|Tashkent
Israel|Israel|31.4|35.0|Jerusalem,Tel Aviv,Israeli
Palestinian territories|Palästina|31.9|35.2|West Bank,Westjordanland,Palestinian,Palästinenser
Gaza|Gazastreifen|31.4|34.4|Gaza Strip
Lebanon|Libanon|33.9|35.9|Beirut,Lebanese
Syria|Syrien|35.0|38.5|Damascus,Damaskus,Syrian
Iraq|Irak|33.0|44.0|Baghdad,Bagdad,Iraqi
Iran|Iran|32.5|54.0|Tehran,Teheran,Iranian
Saudi Arabia|Saudi-Arabien|24.0|45.0|Riyadh,Riad,Saudi
Yemen|Jemen|15.5|47.5|Sanaa,Houthi,Huthi
Oman|Oman|21.0|57.0|Muscat
United Arab Emirates|Vereinigte Arabische Emirate|24.3|54.0|UAE,Dubai,Abu Dhabi
Qatar|Katar|25.3|51.2|Doha
Kuwait|Kuwait|29.3|47.6|
Jordan|Jordanien|31.0|36.5|Amman
Egypt|Ägypten|26.5|30.0|Cairo,Kairo,Egyptian
Libya|Libyen|27.0|17.0|Tripoli
Tunisia|Tunesien|34.0|9.5|Tunis
Algeria|Algerien|28.0|2.6|Algiers
Morocco|Marokko|31.8|-7.1|Rabat
Sudan|Sudan|15.5|30.0|Khartoum
South Sudan|Südsudan|7.0|30.0|Juba
Ethiopia|Äthiopien|9.1|40.5|Addis Ababa
Somalia|Somalia|5.2|46.2|Mogadishu
Kenya|Kenia|0.2|37.9|Nairobi
Uganda|Uganda|1.3|32.4|Kampala
Tanzania|Tansania|-6.4|34.9|Dodoma
Democratic Republic of Congo|Demokratische Republik Kongo|-2.9|23.7|DR Congo,Congo,Kongo,Kinshasa
Rwanda|Ruanda|-1.9|29.9|Kigali
Nigeria|Nigeria|9.1|8.7|Abuja,Lagos,Nigerian
Ghana|Ghana|7.9|-1.0|Accra
Senegal|Senegal|14.5|-14.5|Dakar
Mali|Mali|17.6|-3.5|Bamako
Niger|Niger|17.6|8.1|Niamey
Burkina Faso|Burkina Faso|12.3|-1.6|Ouagadougou
Cameroon|Kamerun|5.7|12.7|Yaounde,Yaoundé
Ivory Coast|Elfenbeinküste|7.6|-5.5|Abidjan
Angola|Angola|-12.3|17.5|Luanda
Zambia|Sambia|-13.1|27.8|Lusaka
Zimbabwe|Simbabwe|-19.0|29.8|Harare
Mozambique|Mosambik|-18.7|35.5|Maputo
Madagascar|Madagaskar|-19.4|46.7|Antananarivo
South Africa|Südafrika|-29.0|24.0|Pretoria,Johannesburg,Cape Town,Kapstadt
Namibia|Namibia|-22.0|17.0|Windhoek
India|Indien|22.0|79.0|New Delhi,Delhi,Mumbai,Indian,Modi
Pakistan|Pakistan|30.0|69.5|Islamabad,Pakistani
Afghanistan|Afghanistan|34.0|66.0|Kabul,Taliban
Bangladesh|Bangladesch|23.7|90.3|Dhaka
Sri Lanka|Sri Lanka|7.8|80.7|Colombo
Nepal|Nepal|28.3|84.0|Kathmandu
Myanmar|Myanmar|21.0|96.0|Burma,Yangon
Thailand|Thailand|15.0|101.0|Bangkok,Thai
Vietnam|Vietnam|16.0|107.0|Hanoi,Vietnamese
Cambodia|Kambodscha|12.6|105.0|Phnom Penh
Malaysia|Malaysia|4.2|102.0|Kuala Lumpur,Malaysian
Singapore|Singapur|1.35|103.8|
Indonesia|Indonesien|-2.5|118.0|Jakarta,Indonesian,Bali
Philippines|Philippinen|12.9|122.0|Manila,Philippine
China|China|35.0|103.0|Beijing,Peking,Chinese,Shanghai,Xi Jinping
Hong Kong|Hongkong|22.3|114.2|
Taiwan|Taiwan|23.7|121.0|Taipei,Taiwanese
Japan|Japan|36.0|138.0|Tokyo,Japanese
South Korea|Südkorea|36.5|127.8|Seoul
North Korea|Nordkorea|40.0|127.0|Pyongyang
Mongolia|Mongolei|47.0|104.0|Ulaanbaatar
Australia|Australien|-25.0|134.0|Sydney,Canberra,Melbourne,Australian
New Zealand|Neuseeland|-41.0|174.0|Wellington,Auckland
Papua New Guinea|Papua-Neuguinea|-6.3|147.0|Port Moresby
Fiji|Fidschi|-17.7|178.0|Suva
United States|USA|39.0|-98.0|US,U.S.,America,American,Washington,White House,Trump,New York,Los Angeles,California,Texas,Pentagon,Vereinigte Staaten,Weißes Haus
Canada|Kanada|57.0|-100.0|Ottawa,Canadian,Toronto
Mexico|Mexiko|23.6|-102.5|Mexico City,Mexican
Cuba|Kuba|21.8|-79.0|Havana,Havanna,Cuban
Haiti|Haiti|19.0|-72.3|Port-au-Prince
Dominican Republic|Dominikanische Republik|18.9|-70.5|Santo Domingo
Jamaica|Jamaika|18.1|-77.3|Kingston
Panama|Panama|8.5|-80.0|
Colombia|Kolumbien|4.6|-74.1|Bogotá,Bogota,Colombian
Venezuela|Venezuela|7.0|-66.0|Caracas,Maduro,Venezuelan
Ecuador|Ecuador|-1.4|-78.4|Quito
Peru|Peru|-9.2|-75.0|Lima,Peruvian
Bolivia|Bolivien|-16.7|-64.7|La Paz
Chile|Chile|-33.0|-71.0|Santiago,Chilean
Argentina|Argentinien|-34.0|-64.0|Buenos Aires,Argentine,Argentinian,Milei
Brazil|Brasilien|-10.0|-52.0|Brasília,Brasilia,Rio de Janeiro,Brazilian,São Paulo,Sao Paulo
Uruguay|Uruguay|-32.8|-56.0|Montevideo
Paraguay|Paraguay|-23.4|-58.4|Asunción
Greenland|Grönland|72.0|-40.0|
"""

GAZ_MAP = {}
for _line in GAZETTEER.strip().splitlines():
    _en, _de, _la, _lo, _al = _line.split("|")
    _e = (_en, _de, float(_la), float(_lo))
    for _n in {_en, _de, *[a for a in _al.split(",") if a]}:
        GAZ_MAP.setdefault(_n, _e)
GAZ_RE = re.compile(r"(?<!\w)(" + "|".join(
    re.escape(n) for n in sorted(GAZ_MAP, key=len, reverse=True)) + r")(?:s|es)?(?!\w)")


# ---------- Helpers ----------
def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _load_feeds():
    feeds = _load_json(FEEDS_FILE)
    if not isinstance(feeds, list) or not feeds:
        _save_json(FEEDS_FILE, DEFAULT_FEEDS)
        feeds = DEFAULT_FEEDS
    return feeds


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _clean(s, limit=700):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"\s+", " ", html.unescape(s)).strip()
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"

def norm_link(url):
    """Link without query string, fragment and trailing slash (tracking parameters differ per feed)."""
    u = urllib.parse.urlsplit(url or "")
    return (u.netloc.lower() + u.path.rstrip("/")) if u.netloc else ""


def dedupe(items):
    """One entry per article: same link (ignoring parameters) or same title in the same language."""
    out, by_link, by_title = [], {}, {}
    for it in items:
        lk = norm_link(it.get("link"))
        tk = (it.get("lang"), re.sub(r"\W+", "", str(it.get("title", "")).casefold()))
        idx = by_link.get(lk) if lk else None
        if idx is None:
            idx = by_title.get(tk)
        if idx is None:
            idx = len(out)
            out.append(it)
        else:
            old = out[idx]
            # keep the entry with the better location (exact beats approximate beats none)
            if old.get("lat") is None and it.get("lat") is not None or \
                    old.get("approx") and it.get("lat") is not None and not it.get("approx"):
                out[idx] = it
        if lk:
            by_link[lk] = idx
        by_title[tk] = idx
    return out

def _ts(s):
    if not s:
        return time.time()
    try:
        return parsedate_to_datetime(s).timestamp()
    except Exception:
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return time.time()


def _get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def locate(title, summary, feed):
    m = GAZ_RE.search(title) or GAZ_RE.search(summary[:400])
    if m:
        en, de, lat, lon = GAZ_MAP[m.group(1)]
        return (de if feed["lang"] == "de" else en), lat, lon, False
    reg = REGION_CENTER.get(feed.get("region") or "")
    if reg:
        return (reg[0] if feed["lang"] == "de" else reg[1]), reg[2], reg[3], True
    return None, None, None, False


def fetch_feed(feed):
    root = ET.fromstring(_get(feed["url"]))
    out = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        f = {}
        for ch in el:
            k = _local(ch.tag)
            if k == "link":
                f.setdefault("link", ch.get("href") or (ch.text or "").strip())
            elif k in ("title", "description", "summary", "content",
                       "pubdate", "published", "updated", "date"):
                f.setdefault(k, (ch.text or "").strip())
        title = _clean(f.get("title"), 300)
        if not title:
            continue
        summary = _clean(f.get("description") or f.get("summary") or f.get("content"))
        date = f.get("pubdate") or f.get("published") or f.get("updated") or f.get("date")
        place, lat, lon, approx = locate(title, summary, feed)
        link = f.get("link", "")
        out.append({
            "id": hashlib.sha1((norm_link(link) or link or title).encode("utf-8")).hexdigest()[:12],
            "title": title, "summary": summary, "link": link,
            "source": feed["name"], "lang": feed["lang"], "ts": _ts(date),
            "place": place, "lat": lat, "lon": lon, "approx": approx,
        })
    return out

def _sep(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    c = math.sin(la1) * math.sin(la2) + math.cos(la1) * math.cos(la2) * math.cos(lo1 - lo2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def loc_key(i):
    return (round(i["lat"], 1), round(i["lon"], 1))


def select(items, st, visible=None, limit=None):
    langs = [l for l, k in (("de", "lang_de"), ("en", "lang_en")) if st[k]]
    oldest = time.time() - float(st["max_age_h"]) * 3600
    cand = [i for i in items
            if i["lat"] is not None and i["lang"] in langs and i["ts"] >= oldest
            and (visible is None or visible(i))]
    limit = int(limit or st["max_labels"])
    chosen = []
    # tier 0: best item per location; tier 1: second best, used only if tier 0 does not fill the limit
    for tier in (0, 1):
        pools = []
        for lang in langs:
            per = {}
            for i in sorted((c for c in cand if c["lang"] == lang),
                            key=lambda i: (i["approx"], -i["ts"])):
                per.setdefault(loc_key(i), []).append(i)
            pools.append(sorted((v[tier] for v in per.values() if len(v) > tier),
                                key=lambda i: (i["approx"], -i["ts"])))
        while len(chosen) < limit and any(pools):
            for pool in pools:
                while pool:
                    i = pool.pop(0)
                    k = loc_key(i)
                    # the second item of a place is compared with other places only
                    if all(_sep(i, c) >= MIN_SEP_DEG for c in chosen
                           if tier == 0 or loc_key(c) != k):
                        chosen.append(i)
                        break
                if len(chosen) >= limit:
                    break
    return chosen

def shorten(title, n):
    if len(title) <= n:
        return title
    cut = title[:n - 1]
    k = cut.rfind(" ")
    if k > n * 0.5:
        cut = cut[:k]
    return cut.rstrip(" ,.;:-–") + "…"


def _overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


# ---------- Module ----------
class NewsModule(Module):
    name = "news"
    title = "News"
    order = 35
    default_settings = {
        "enabled": True,
        "interval_min": 60,
        "lang_de": True,
        "lang_en": True,
        "max_labels": 12,
        "label_len": 20,
        "max_age_h": 48,
        "show_credit": True,
        "click_open": True,
        "check_icons": True,
    }
    settings_schema = [
        {"key": "enabled", "label": "Active", "type": "bool"},
        {"key": "interval_min", "label": "Interval (min, at least 30)", "type": "int",
         "min": 30, "max": 720},
        {"key": "lang_de", "label": "German", "type": "bool"},
        {"key": "lang_en", "label": "English", "type": "bool"},
        {"key": "max_labels", "label": "Max. labels", "type": "int", "min": 3, "max": 30},
        {"key": "label_len", "label": "Characters per label", "type": "int", "min": 12, "max": 30},
        {"key": "max_age_h", "label": "Max. age (hours)", "type": "int",
         "min": 6, "max": 168},
        {"key": "show_credit", "label": "Show source credit", "type": "bool"},
        {"key": "click_open", "label": "Click on label opens article", "type": "bool"},
        {"key": "check_icons", "label": "Desktop icons take precedence", "type": "bool"},
    ]

    def __init__(self, settings=None):
        super().__init__(settings)
        self.last_try = 0.0
        self.layout = {}

    def settings_changed(self, old, new):
        return self.data is None or any(
            old.get(k) != new.get(k) for k in ("enabled", "lang_de", "lang_en"))

    def fetch(self):
        now = time.time()
        st = self.settings
        langs = [l for l, k in (("de", "lang_de"), ("en", "lang_en")) if st[k]]
        if not langs:
            return {"items": [], "ts": now, "langs": []}
        cached = _load_json(NEWS_FILE) or {}

        if cached and cached.get("items"):
            clean_items = dedupe(cached["items"])
            if len(clean_items) != len(cached["items"]):
                cached["items"] = clean_items
                _save_json(NEWS_FILE, cached)

        same = cached.get("langs") == langs
        if same and now - cached.get("ts", 0) < MIN_GAP_S:
            return cached
        if same and now - self.last_try < 300:
            return cached
        self.last_try = now

        feeds = [f for f in _load_feeds() if f.get("lang") in langs]
        items, ok = {}, 0
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [(f, ex.submit(fetch_feed, f)) for f in feeds]
            for f, fu in futs:
                try:
                    lst = fu.result()
                except Exception as e:
                    print(f"[news] feed error {f.get('name')} {f.get('url')}: {e!r}")
                    continue
                ok += 1
                for it in lst:
                    items.setdefault(it["id"], it)
        if ok == 0:
            raise RuntimeError("no news feeds reachable")
        lst = dedupe(sorted(items.values(), key=lambda i: -i["ts"]))[:500]
        data = {"ts": now, "langs": langs, "items": lst}
        _save_json(NEWS_FILE, data)
        located = sum(1 for i in lst if i["lat"] is not None)
        print(f"[news] {len(lst)} items ({located} located) from {ok}/{len(feeds)} feeds")
        return data

    def draw(self, cv, view):
        boxes = self._paint(cv, view)
        self.layout[cv.mon_idx] = (time.time(), cv.rect, (cv.sw, cv.sh), boxes)

    def hit(self, x, y):
        entries = list(self.layout.values())
        if not entries:
            return None
        newest = max(e[0] for e in entries)
        for ts, rect, size, boxes in entries:
            if ts < newest - 120:
                continue
            l, t, r, b = rect
            if l <= x < r and t <= y < b:
                px = (x - l) / (r - l) * size[0] * backdrop.SS
                py = (y - t) / (b - t) * size[1] * backdrop.SS
                for iid, x0, y0, x1, y1 in boxes:
                    if x0 <= px <= x1 and y0 <= py <= y1:
                        return iid
                return None
        return None

    def _paint(self, cv, view):
        D = self.data
        if not D or not D.get("items"):
            return []
        st = self.settings
        want = int(st["max_labels"])
        # Offer more candidates than wanted: those that find no free spot are skipped
        sel = select(D["items"], st,
                     lambda i: float(view.project(i["lon"], i["lat"])[2]) >= 0.12,
                     want * 4)
        if not sel:
            return []
        layer, d = overlay(cv)
        font = get_font(14 * cv.scale)
        l0, t0, r0, b0 = font.getbbox("Ag")
        h = b0 - t0
        pad = 5 * cv.scale
        lw = max(1, int(cv.scale))
        gap = 9 * cv.scale
        rise = 6 * cv.scale
        img_w, img_h = cv.img.size
        # label slots around the point: right/left, above/below
        slots = ((1, -1), (1, 1), (-1, -1), (-1, 1))
        taken, used, boxes = [], set(), []
        for it in sel:
            if len(boxes) >= want:
                break
            x, y, z = view.project(it["lon"], it["lat"])
            X, Y = cv.px(float(x), float(y))
            X, Y = float(X), float(Y)
            text = shorten(it["title"], int(st["label_len"]))
            bw = font.getlength(text) + 2 * pad
            bh = h + 2 * pad
            box = None
            side = 1
            for sx, sy in slots:
                bx = X + gap if sx > 0 else X - gap - bw
                by = Y - bh - rise if sy < 0 else Y + rise
                cand = [bx, by, bx + bw, by + bh]
                if cand[0] < 0 or cand[1] < 0 or cand[2] > img_w or cand[3] > img_h:
                    continue
                test = [cand[0] - 3, cand[1] - 3, cand[2] + 3, cand[3] + 3]
                if any(_overlap(test, o) for o in taken) or not cv.box_free(cand):
                    continue
                box, side = cand, sx
                break
            if box is None:
                continue
            taken.append(box)
            cv.reserve(box)
            used.add(it["source"])
            col = LANG_COL.get(it["lang"], (255, 255, 255))
            cy = (box[1] + box[3]) / 2
            ex = box[0] if side > 0 else box[2]
            d.line([(X, Y), (ex, cy)], fill=col + (200,), width=lw)
            r = 3 * cv.scale
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=col + (255,), outline=(0, 0, 0, 200))
            d.rounded_rectangle(box, radius=4 * cv.scale, fill=(8, 14, 28, 185),
                                outline=col + (210,), width=lw)
            d.text((box[0] + pad, cy), text, font=font, fill=(255, 255, 255, 255), anchor="lm")
            boxes.append((it["id"], *box))
        if st["show_credit"] and used:
            cv.add_credit(tr("News: {sources}", sources=" · ".join(sorted(used))))
        cv.composite(layer)
        return boxes

MODULE = NewsModule
