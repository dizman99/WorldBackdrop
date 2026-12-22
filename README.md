# WorldBackdrop

> **perplexity generated Project** – this program was written together with Perplexity (AI-assisted) and tested by hand by its author.

WorldBackdrop turns your Windows desktop wallpaper into a living picture of the planet: a stylised, orthographic globe with day and night, covered by switchable **modules** – weather, your own flights, air traffic, news, travel destinations, constellations, crisis areas and satellites. It runs quietly in the system tray, re-renders the wallpaper on a timer and needs **no account and no API key** for any data source.

<p align="center">
  <img src="screenshots/globe_allFront.PNG" alt="WorldBackdrop with all modules switched on (front view)" width="900">
</p>

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Modules](#modules)
- [Installation](#installation)
- [Usage](#usage)
- [Settings](#settings)
- [Your data and privacy](#your-data-and-privacy)
- [Data sources and attribution](#data-sources-and-attribution)
- [Writing your own module](#writing-your-own-module)
- [Project layout](#project-layout)
- [Known limitations](#known-limitations)
- [License](#license)

## Features

- Orthographic globe (Natural Earth land, soft glow) rendered at 2× supersampling in a 1920×1080 design space and scaled to your screen.
- Day/night shading computed locally from the position of the Sun, with a free choice of the view centre (system time zone, Greenwich or a manual longitude) and tilt.
- **Second monitor shows the far side of the Earth** (front and back view, can be swapped).
- Modules are small plug-ins: each one has its own timer, or all of them run on one master timer.
- Shared label layout: modules claim label space in a defined priority order and labels try several positions around their point instead of being dropped.
- Clickable labels (news, crisis areas, satellites) – a click on the wallpaper opens a details window. Desktop icons keep precedence.
- Pauses itself when you are idle, when the screensaver runs or the session is locked, and slows down on battery power.
- English and German user interface (changes after a restart).
- Optional start with Windows, single-instance protection, logging to `%LOCALAPPDATA%\WorldBackdrop\backdrop.log`.
- Runs as a Python script or as a one-file executable (PyInstaller) without a console window.

## Screenshots

<table>
  <tr>
    <td align="center"><img src="screenshots/globe_blank.PNG" width="420"><br><sub>The globe without any module</sub></td>
    <td align="center"><img src="screenshots/globe_allBack.PNG" width="420"><br><sub>All modules, far side (second monitor)</sub></td>
  </tr>
</table>

### Tray icon and menu

<table>
  <tr>
    <td align="center"><img src="screenshots/systray_icon.PNG"><br><sub>Tray icon</sub></td>
    <td align="center"><img src="screenshots/systray_rightclick.PNG"><br><sub>Tray menu</sub></td>
  </tr>
</table>

## Modules

Every module can be switched on and off in the settings dialog and has its own interval, sizes and limits. Intervals and quantities are capped in the dialog **and in the code** so that the free tiers of the data sources are never exceeded, even if `settings.json` is edited by hand.

### Day and night

Shades the night side and marks the Sun. Pure calculation, no network access.

<img src="screenshots/globe_daynight.PNG" width="640">

### Grid + London

A longitude/latitude grid with an adjustable step and an optional marker for London (the Greenwich reference).

<img src="screenshots/globe_grid.PNG" width="640">

### Weather

Current temperature and weather icon (clear, cloudy, rain, snow, thunder, fog – day and night variants) for about 110 cities. Cities are thinned out by a minimum distance so that the globe stays readable.

<img src="screenshots/globe_weather.PNG" width="640">

### My flights

Follow a watch list of flight numbers (for example `LH400, QFA63`). The route comes from adsbdb, the live position from adsb.lol; flights on the ground are polled less often. At most 8 flights are followed to stay inside the free request budget.

<img src="screenshots/globe_myFlights.PNG" width="640">

### Air traffic

A cloud of dots for the aircraft currently reported worldwide, optionally coloured by altitude and with short trails in the direction of flight. Uses anonymous OpenSky access; the module enforces a minimum interval of 15 minutes and a daily attempt limit. Coverage is poor over the oceans.

<img src="screenshots/globe_airTraffic.PNG" width="640">

### News

Headlines from BBC News and Deutsche Welle (German and/or English), placed on the globe with a built-in country gazetteer. Labels avoid each other, at most two labels per country are used, and only when the requested number of labels is not reached otherwise. Clicking a label opens a news window with the summary and a link to the article.

<table>
  <tr>
    <td><img src="screenshots/globe_news.PNG" width="520"></td>
    <td><img src="screenshots/details_news.PNG" width="420"></td>
  </tr>
  <tr>
    <td align="center"><sub>Headlines on the globe</sub></td>
    <td align="center"><sub>Details window after a click on a label</sub></td>
  </tr>
</table>

### Travel destinations

Enter where you live and where you travel – country or region on the left, place on the right, no coordinates needed. Places are looked up with the Open-Meteo geocoding service and stored locally. The globe shows lines from home to every destination.

<table>
  <tr>
    <td><img src="screenshots/globe_travel.PNG" width="520"></td>
    <td><img src="screenshots/setup_travelDestinations.PNG" width="420"></td>
  </tr>
</table>

### Constellations

White stars and lines for the constellations you choose, placed exactly where each star stands on the axis through the centre of the Earth, floating above the atmosphere. The positions follow Greenwich sidereal time, so the sky moves with the Earth's rotation. The selection dialog offers the zodiac, all 88 constellations and a few bright single stars (Sirius, Polaris, …).

<table>
  <tr>
    <td><img src="screenshots/globe_constellations.PNG" width="520"></td>
    <td><img src="screenshots/setup_constellations.PNG" width="420"></td>
  </tr>
</table>

### Crisis areas

Areas where something is happening right now, outlined and filled in a colour that belongs to the topic:

| Topic | Colour | Source |
|---|---|---|
| Flood | cyan | GDACS (orange and red alerts) |
| Drought | ochre | GDACS (orange and red alerts) |
| Wildfire | red-orange | GDACS (orange and red alerts) |
| Armed conflict | magenta | UCDP Candidate Events |

Orange alerts get a lighter fill, red alerts a stronger fill and a thicker outline. Conflict areas are circles around clusters of reported fatal events, summed per country; the period and the data version are shown in the label details. The UCDP data lags behind by about a month and is not shown at all when it gets older than 75 days or the download is no longer available. Fatality figures are estimates, the areas are approximations. A click on a label opens a details window.

<table>
  <tr>
    <td><img src="screenshots/globe_crisis.PNG" width="520"></td>
    <td><img src="screenshots/details_conflicts.PNG" width="420"></td>
  </tr>
  <tr>
    <td align="center"><sub>Crisis areas on the globe</sub></td>
    <td align="center"><sub>Details window after a click on a label</sub></td>
  </tr>
</table>

### Satellites

Positions of the International Space Station, Tiangong, the Hubble Space Telescope, GPS, Galileo and the Starlink constellation, calculated locally with SGP4 from CelesTrak orbital elements. Low orbits are drawn at their real height above the globe, high orbits (GPS, Galileo) as rings at the point directly below the satellite. ISS, Tiangong and Hubble get a ground track for ±45 minutes. For your location (coordinates or the home place of the travel module) the next passes of these satellites are computed, with a flag whether you can see them (it is dark at your place and the satellite is still lit by the Sun). The next visible pass is part of the label, a click lists all passes.

<img src="screenshots/globe_satellites.PNG" width="640">

<table>
  <tr>
    <td><img src="screenshots/details_satellites.PNG" width="520"></td>
    <td><img src="screenshots/setup_satelliteGroups.PNG" width="380"></td>
  </tr>
  <tr>
    <td align="center"><sub>Passes over your location (click on a label)</sub></td>
    <td align="center"><sub>Choosing the satellite groups</sub></td>
  </tr>
</table>

## Installation

**Requirements**

- Windows 10 or 11 (the program uses the Windows API for the wallpaper, the tray, desktop clicks and power state)
- Python 3.10 or newer

```bat
git clone https://github.com/<user>/WorldBackdrop.git
cd WorldBackdrop
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

The land map (Natural Earth, 110 m) and the constellation lines are downloaded on first start and cached; nothing else has to be set up. No account, no API key.

## Usage

```bat
python app.py              start in the tray
python app.py --show       start and open the settings dialog immediately
python backdrop.py --no-set   render one image without touching the wallpaper
```

A left click on the tray icon opens the settings; the right-click menu offers *Refresh now*, *Pause / Resume*, *Travel destinations…*, *News…*, *Swap front/back view* and *Quit*.

### Build a single executable

```bat
build_exe.bat
```

installs PyInstaller and the dependencies and builds a one-file, console-less executable with the icon from `worldbackdrop.ico`. The spec file reads the `modules` folder itself, so new modules are picked up automatically. New third-party libraries must be added to `hiddenimports` in `WorldBackdrop.spec` and to `build_exe.bat`.

## Settings

The settings dialog has three tabs and keeps the language of your choice (restart required).

| Tab | Content |
|---|---|
| General | view centre and tilt, one or two monitors, timers (master interval, minimum time between renders), energy options, start with Windows, language |
| Modules | one section per module with its interval, quantities, sizes and switches |
| Status | pause state, last render, view centre and, per module, the last fetch and the last error |

<table>
  <tr>
    <td align="center"><img src="screenshots/setup_general.PNG" width="300"><br><sub>General</sub></td>
    <td align="center"><img src="screenshots/setup_modules.PNG" width="300"><br><sub>Modules</sub></td>
    <td align="center"><img src="screenshots/setup_status.PNG" width="300"><br><sub>Status</sub></td>
  </tr>
</table>

Settings are stored in `%LOCALAPPDATA%\WorldBackdrop\settings.json`. Changes of the file are picked up while the program runs.

## Your data and privacy

- There is no account, no telemetry and no API key.
- Everything the program stores lives in `%LOCALAPPDATA%\WorldBackdrop` (settings, rendered images, cached map and feed data, orbital elements, your travel places, the log). Nothing of it belongs into the repository.
- The program connects only to the services listed below, always with a plain request that contains no personal data. The *My flights* watch list, your travel places and your coordinates for satellite passes stay on your computer; only place names for the geocoding and flight numbers for the flight lookups are sent to the respective service.

## Data sources and attribution

All sources are free to use without an account. Several of them are free **for non-commercial use only**, so WorldBackdrop is meant for personal use. Please read the terms of each service before you use it in any other way. The credit line at the bottom of the wallpaper names the sources of the active modules.

| Service | Used for | Terms and limits |
|---|---|---|
| [Natural Earth](https://www.naturalearthdata.com/) | land map (110 m) | public domain |
| [Open-Meteo](https://open-meteo.com/) | weather, place search | CC BY 4.0; free API for non-commercial use, fewer than 10,000 calls per day |
| [adsb.lol](https://www.adsb.lol/) | live position of watched flights | ODbL 1.0; 500 requests per day per IP without key |
| [adsbdb](https://www.adsbdb.com/) | flight routes | public API, no key |
| [OpenSky Network](https://opensky-network.org/) | air traffic | anonymous access, 400 credits per day; non-profit and non-commercial use |
| [BBC News RSS](https://www.bbc.co.uk/news) | headlines | the BBC allows individuals to show its News feed unchanged with credit to BBC News |
| [Deutsche Welle RSS](https://www.dw.com/) | headlines | public RSS feeds |
| [GDACS](https://www.gdacs.org/) | flood, drought and wildfire alerts | Global Disaster Alert and Coordination System; credit the source |
| [UCDP Candidate Events](https://ucdp.uu.se/downloads/) | armed conflict | CC BY 4.0; cite Uppsala Conflict Data Program |
| [CelesTrak](https://celestrak.org/) | orbital elements | no key; one download per group about every three hours |
| [d3-celestial](https://github.com/ofrohn/d3-celestial) | constellation lines | BSD 3-Clause, © Olaf Frohn |

Python libraries: [Pillow](https://python-pillow.org/), [NumPy](https://numpy.org/), [pystray](https://github.com/moses-palmer/pystray), [sgp4](https://github.com/brandon-rhodes/python-sgp4), [truststore](https://github.com/sethmlarson/truststore).

## Writing your own module

A module is one file in the `modules` folder. It is found automatically. The smallest example is `modules/grid.py`:

```python
from module_api import Module, overlay

class HelloModule(Module):
    name = "hello"                       # key in settings.json
    title = "Hello"                      # shown in the dialog (translated via i18n.tr)
    order = 50                           # drawing order, small = bottom
    default_settings = {"enabled": True, "interval_min": 10}
    settings_schema = Module.settings_schema        # fields of the settings dialog

    def fetch(self):                     # runs in the worker thread, may block
        return {"lon": 8.0, "lat": 52.0}

    def draw(self, cv, view):            # self.data holds the result of fetch()
        layer, d = overlay(cv)
        x, y, z = view.project(self.data["lon"], self.data["lat"])
        if z > 0:                        # z > 0: front side of the globe
            X, Y = cv.px(x, y)
            r = 5 * cv.scale
            d.ellipse([X - r, Y - r, X + r, Y + r], fill=(255, 200, 60, 255))
        cv.composite(layer)

MODULE = HelloModule
```

Guidelines:

- Source strings are English; translations live in `lang_de.py`. Every new visible text (title, field labels, credits, messages) needs an entry there.
- Use only free sources that work without an account. Limit intervals and quantities with `min`/`max` in `settings_schema` **and** enforce them in the code.
- Claim label space with `cv.box_free(box)` / `cv.reserve(box)`, and report the source with `cv.add_credit(...)`.
- Settings field types: `bool`, `int`, `float`, `optfloat`, `autonum`, `text`, `choice` and `multichoice` (checklist with presets).
- Clickable modules provide `hit(x, y)`; `app.py` forwards desktop clicks to every module that has one.

## Project layout

```
app.py                  entry point: tray icon, windows, click handling
engine.py               worker thread, module discovery, scheduling, rendering
backdrop.py             globe, projection, canvas, label space
module_api.py           base class and drawing helpers for modules
setup_dialog.py         settings dialog (tabs, fields, checklist picker)
news_window.py          news details window
catastrophy_window.py   crisis areas details window
satellite_window.py     satellite passes window
travel_window.py        travel destinations dialog
geocode.py              place search
click_watcher.py        click detection on the desktop
power.py                idle, screensaver, session lock, battery
autostart.py            start with Windows
i18n.py, lang_de.py     translation
make_icon.py            renders the icon from the real globe
build_exe.bat, WorldBackdrop.spec   executable build
modules/                daynight, grid, weather, flights, traffic, news, travel,
                        constellations, catastrophy, satellites
screenshots/            images used in this file
```

## Known limitations

- Windows only (uses `ctypes`, `winreg` and the Windows shell).
- Two monitors with different resolutions or offset positions in span mode have not been tested thoroughly.
- News: the location of a headline is detected from a built-in country list, so headlines without a country name have no label. German headlines come from Deutsche Welle only.
- Air traffic: the anonymous OpenSky access has no coverage over the oceans.
- Crisis areas: conflict data is about a month old; natural events depend on the GDACS alert level.
- A language change takes effect after a restart.

## License

The source code is released under the [MIT License](LICENSE). The licenses and terms of the data sources and libraries listed above apply to their respective content.
