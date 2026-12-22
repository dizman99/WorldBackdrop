"""Tiny translation helper.

Source strings in the code are English. lang_de.py holds the German table.
Unknown strings fall back to the English source text.
"""
import ctypes

_state = {"lang": "en", "table": {}}

# English display names for the German city names used in the weather module
CITY_EN = {
    "Rom": "Rome", "Moskau": "Moscow", "Kairo": "Cairo", "Mexiko-Stadt": "Mexico City",
    "Tokio": "Tokyo", "Peking": "Beijing", "Singapur": "Singapore", "Athen": "Athens",
    "Lissabon": "Lisbon", "Warschau": "Warsaw", "Kiew": "Kyiv", "Havanna": "Havana",
    "Hongkong": "Hong Kong", "Taschkent": "Tashkent", "Nowosibirsk": "Novosibirsk",
    "Jekaterinburg": "Yekaterinburg", "Jakutsk": "Yakutsk", "Wladiwostok": "Vladivostok",
    "Karatschi": "Karachi", "Teheran": "Tehran", "Bagdad": "Baghdad", "Riad": "Riyadh",
    "Bukarest": "Bucharest", "Algier": "Algiers", "Khartum": "Khartoum",
    "Addis Abeba": "Addis Ababa", "Daressalam": "Dar es Salaam", "Kapstadt": "Cape Town",
    "Windhuk": "Windhoek", "Panama-Stadt": "Panama City",
}


def system_language():
    try:
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "de" if (lid & 0x3FF) == 0x07 else "en"
    except Exception:
        return "en"


def set_language(setting="auto"):
    """setting: "auto" (system language), "de" or "en". Returns the language in use."""
    lang = setting if setting in ("de", "en") else system_language()
    table = {}
    if lang == "de":
        from lang_de import STRINGS
        table = STRINGS
    _state["lang"] = lang
    _state["table"] = table
    return lang


def current_language():
    return _state["lang"]


def tr(text, **kw):
    out = _state["table"].get(text, text)
    return out.format(**kw) if kw else out


def place_name(name):
    """Display name for a place stored with its German name."""
    return CITY_EN.get(name, name) if _state["lang"] == "en" else name


set_language("auto")
