"""Place name -> coordinates via the Open-Meteo geocoding API (free, no key), with a persistent cache."""
import json
import os
import re
import urllib.parse
import urllib.request

import backdrop

URL = "https://geocoding-api.open-meteo.com/v1/search"
UA = "WorldBackdrop/0.1 (desktop wallpaper; place lookup)"
CACHE_FILE = os.path.join(backdrop.APP_DIR, "geocode_cache.json")

# Common spellings -> ISO 3166-1 alpha-2 country codes (German and English)
ALIASES = {
    "usa": "US", "us": "US", "u.s.": "US", "u.s.a.": "US", "amerika": "US", "america": "US",
    "vereinigte staaten": "US", "vereinigte staaten von amerika": "US",
    "united states": "US", "united states of america": "US",
    "uk": "GB", "u.k.": "GB", "großbritannien": "GB", "grossbritannien": "GB",
    "vereinigtes königreich": "GB", "united kingdom": "GB", "great britain": "GB",
    "vae": "AE", "uae": "AE", "vereinigte arabische emirate": "AE",
    "holland": "NL", "tschechien": "CZ", "czechia": "CZ",
}


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).casefold()


def _get(params):
    req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache):
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass


def _match_region(results, region):
    nr = _norm(region)
    out = []
    for r in results:
        names = [r.get("country"), r.get("country_code"), r.get("admin1"),
                 r.get("admin2"), r.get("admin3"), r.get("admin4")]
        if nr in [_norm(n) for n in names]:
            out.append(r)
    return out


def lookup(region, place, langs=("de", "en")):
    """Returns {"lat", "lon", "found"} or None. Results are cached permanently."""
    region, place = (region or "").strip(), (place or "").strip()
    if not place:
        return None
    key = f"{_norm(region)}|{_norm(place)}"
    cache = _load_cache()
    if key in cache:
        return cache[key]
    code = ALIASES.get(_norm(region))
    if code is None and re.fullmatch(r"[A-Za-z]{2}", region):
        code = region.upper()
    hit = None
    for lang in langs:
        if code:
            queries = [(place, code, False)]
        elif region:
            queries = [(f"{place}, {region}", None, False), (place, None, True)]
        else:
            queries = [(place, None, False)]
        for q, cc, filt in queries:
            params = {"name": q, "count": 10, "language": lang, "format": "json"}
            if cc:
                params["countryCode"] = cc
            js = _get(params)
            results = js.get("results") or []
            if results and filt:
                results = _match_region(results, region)
            if results:
                hit = results[0]
                break
        if hit:
            break
    if not hit:
        return None
    found = ", ".join(x for x in (hit.get("name"), hit.get("admin1"), hit.get("country")) if x)
    res = {"lat": float(hit["latitude"]), "lon": float(hit["longitude"]), "found": found}
    cache[key] = res
    _save_cache(cache)
    return res
