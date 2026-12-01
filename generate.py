"""Builds the Kindle dashboard image (calendar, bins, weather, date, word of the day,
on this day, moon phase) and, overnight, NASA's Astronomy Picture of the Day.

Settings live in config.json. Calendar links come from the CALENDAR_URLS
environment variable (one or more iCloud/ICS links, separated by commas)
so they never have to be stored in the code.

Usage:  python generate.py [output.png]
        DEMO=1 python generate.py   -> uses made-up events (for previews)
        FORCE_NIGHT=1 / FORCE_DAY=1 -> pick the night or day screen
        NOW=2026-11-28T08:15        -> pretend it's a set time
"""

import hashlib
import json
import re
import math
import os
import sys
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text())
TZ = ZoneInfo(CONFIG["timezone"])
SW, SH = CONFIG["screen"]["width"], CONFIG["screen"]["height"]
W, H = max(SW, SH), min(SW, SH)  # we draw in landscape, then rotate for the Kindle
S = H / 1072  # scale factor so the layout works on any Kindle screen

BLACK, DARK, MID, LIGHT, WHITE = 0, 60, 120, 215, 255


_fonts = {}


def font(family, weight, size):
    """Inter for body text, Big Shoulders for big numbers and headings, JetBrains Mono for labels."""
    key = (family, weight, round(size * S))
    if key not in _fonts:
        ext = "otf" if family == "Inter" else "ttf"
        _fonts[key] = ImageFont.truetype(str(ROOT / "fonts" / f"{family}-{weight}.{ext}"), key[2])
    return _fonts[key]


# ---------------------------------------------------------------- weather

WMO = {
    0: ("Clear", "sun"), 1: ("Mostly clear", "sun"), 2: ("Partly cloudy", "partly"),
    3: ("Overcast", "cloud"), 45: ("Fog", "fog"), 48: ("Freezing fog", "fog"),
    51: ("Light drizzle", "rain"), 53: ("Drizzle", "rain"), 55: ("Heavy drizzle", "rain"),
    56: ("Freezing drizzle", "rain"), 57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"), 80: ("Showers", "rain"), 81: ("Showers", "rain"),
    82: ("Heavy showers", "rain"), 85: ("Snow showers", "snow"), 86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Thunderstorm", "storm"), 99: ("Thunderstorm", "storm"),
}


def get_weather():
    if os.environ.get("WEATHER_FILE"):  # offline previews
        return json.loads(Path(os.environ["WEATHER_FILE"]).read_text())
    loc = CONFIG["location"]
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": loc["latitude"], "longitude": loc["longitude"],
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "temperature_2m,precipitation_probability,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
            "timezone": CONFIG["timezone"], "forecast_days": 4, "wind_speed_unit": "mph",
        },
        timeout=20,
    )
    r.raise_for_status()
    return r.json()


def draw_icon(d, kind, cx, cy, size, fill=BLACK, bg=WHITE):
    """Simple line-art weather icons that read well on e-ink."""
    s = size / 100
    lw = max(2, round(5 * s))

    def sun(x, y, rad):
        d.ellipse([x - rad, y - rad, x + rad, y + rad], outline=fill, width=lw)
        for i in range(8):
            a = i * math.pi / 4
            d.line([x + math.cos(a) * rad * 1.45, y + math.sin(a) * rad * 1.45,
                    x + math.cos(a) * rad * 1.9, y + math.sin(a) * rad * 1.9], fill=fill, width=lw)

    def cloud(x, y, k=1.0, solid=False):
        parts = [(-22, 4, 20), (0, -10, 26), (24, 2, 20)]
        f = fill if solid else bg
        for ox, oy, r in parts:
            r *= s * k
            d.ellipse([x + ox * s * k - r, y + oy * s * k - r, x + ox * s * k + r, y + oy * s * k + r], fill=f, outline=fill, width=lw)
        d.rectangle([x - 22 * s * k, y + 4 * s * k, x + 24 * s * k, y + 22 * s * k], fill=f)
        d.line([x - 22 * s * k, y + 23 * s * k, x + 24 * s * k, y + 23 * s * k], fill=fill, width=lw)
        if not solid:  # redraw inner outline cleanly
            for ox, oy, r in parts:
                r = r * s * k - lw
                d.ellipse([x + ox * s * k - r, y + oy * s * k - r, x + ox * s * k + r, y + oy * s * k + r], fill=bg)
            d.rectangle([x - 22 * s * k, y + 4 * s * k, x + 24 * s * k, y + 23 * s * k - lw], fill=bg)

    if kind == "sun":
        sun(cx, cy, 22 * s)
    elif kind == "partly":
        sun(cx + 14 * s, cy - 14 * s, 16 * s)
        cloud(cx - 6 * s, cy + 8 * s, 0.9)
    elif kind == "cloud":
        cloud(cx, cy)
    elif kind == "fog":
        for i, w in enumerate([40, 30, 40, 26]):
            yy = cy - 22 * s + i * 15 * s
            d.line([cx - w * s, yy, cx + w * s, yy], fill=fill, width=lw)
    else:
        cloud(cx, cy - 14 * s)
        if kind == "rain":
            for ox in (-18, 0, 18):
                d.line([cx + ox * s, cy + 20 * s, cx + (ox - 7) * s, cy + 38 * s], fill=fill, width=lw)
        elif kind == "snow":
            for ox in (-18, 0, 18):
                r = 4 * s
                d.ellipse([cx + ox * s - r, cy + 28 * s - r, cx + ox * s + r, cy + 28 * s + r], fill=fill)
        elif kind == "storm":
            d.polygon([(cx + 4 * s, cy + 14 * s), (cx - 10 * s, cy + 32 * s), (cx, cy + 32 * s),
                       (cx - 6 * s, cy + 48 * s), (cx + 12 * s, cy + 26 * s), (cx + 2 * s, cy + 26 * s)], fill=fill)


# --------------------------------------------------------------- calendar

def get_events(today):
    if os.environ.get("DEMO"):
        return demo_events(today)
    urls = [u.strip() for u in os.environ.get("CALENDAR_URLS", "").split(",") if u.strip()]
    if not urls:
        return []
    import icalendar
    import recurring_ical_events

    start = datetime.combine(today, time.min, TZ)
    end = start + timedelta(days=CONFIG["calendar_days"])
    events = []
    for url in urls:
        url = url.replace("webcal://", "https://", 1)
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        cal = icalendar.Calendar.from_ical(r.content)
        for ev in recurring_ical_events.of(cal).between(start, end):
            s = ev.get("DTSTART").dt
            e = ev.get("DTEND").dt if ev.get("DTEND") else None
            title = str(ev.get("SUMMARY", "(No title)")).strip()
            if isinstance(s, datetime):
                s = s.astimezone(TZ) if s.tzinfo else s.replace(tzinfo=TZ)
                e = (e.astimezone(TZ) if e.tzinfo else e.replace(tzinfo=TZ)) if isinstance(e, datetime) else None
                if e and e < datetime.now(TZ):
                    continue  # already finished
                events.append({"day": s.date(), "start": s, "end": e, "title": title, "all_day": False})
            else:  # all-day event, possibly multi-day
                last = (e - timedelta(days=1)) if isinstance(e, date) else s
                dd = max(s, today)
                while dd <= last and dd < end.date():
                    events.append({"day": dd, "start": None, "end": None, "title": title, "all_day": True})
                    dd += timedelta(days=1)
    events.sort(key=lambda x: (x["day"], not x["all_day"], x["start"] or datetime.min.replace(tzinfo=TZ)))
    return events


def demo_events(today):
    def at(day, h, m=0):
        return datetime.combine(today + timedelta(days=day), time(h, m), TZ)
    raw = [
        (0, None, None, "Housemate's birthday"),
        (0, at(0, 19, 30), at(0, 21), "Five-a-side football"),
        (1, at(1, 11), at(1, 13), "Gym"),
        (1, at(1, 18), at(1, 22), "Dinner in town"),
        (3, at(3, 9), at(3, 11), "Structures & Dynamics lecture"),
        (3, at(3, 14), at(3, 17), "Aero lab"),
        (4, at(4, 10), at(4, 11), "Maths II tutorial"),
        (5, None, None, "Coursework due"),
    ]
    return [{"day": today + timedelta(days=dd), "start": s, "end": e, "title": t, "all_day": s is None}
            for dd, s, e, t in raw]


# ------------------------------------------------------------------- bins

def council_post(url, payload, hdr, tries=3):
    """POST to the council site, retrying: it often times out (504) for a moment."""
    import time as _time
    for attempt in range(tries):
        try:
            r = requests.post(url, json=payload, headers=hdr, timeout=45)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == tries - 1:
                raise
            _time.sleep(10 * (attempt + 1))


def council_bins(today):
    """Live bin dates from Sheffield City Council's waste services site.

    BIN_ADDRESS (a GitHub secret, so the address isn't public) looks like
    "S1 2AB|12": the postcode, then the house number or name.
    """
    addr = os.environ.get("BIN_ADDRESS", "").strip()
    if not addr:
        return None
    postcode, _, house = (p.strip() for p in addr.partition("|"))
    api = "https://wasteservices.sheffield.gov.uk/api"
    hdr = {"Content-Type": "application/json", "Origin": "https://wasteservices.sheffield.gov.uk"}
    r = council_post(f"{api}/getPropertySearch", {"councilId": "1", "searchQuery": postcode}, hdr)
    props = r.json().get("data", [])
    if not props:
        raise ValueError("no properties for that postcode")
    point = props[0]["id"]
    if house:
        import re
        h = house.upper().replace(" ", "")
        tests = [lambda n: re.search(r"(?<!\w)" + re.escape(h) + r"(?!\w)", n.replace(" ", "") if False else n)]
        m = re.fullmatch(r"(\d+)([A-Z])", h)
        if m:  # "12B" may be written "FLAT B, 12 ..." or "12 B ..."
            num, let = m.groups()
            tests.append(lambda n: re.search(rf"(?<!\w){num}\s*{let}(?!\w)", n))
            tests.append(lambda n: re.search(rf"FLAT\s+{let}\b", n) and re.search(rf"(?<!\w){num}(?!\w)", n))
        for test in tests:
            hit = next((pr for pr in props if test(str(pr.get("name", "")).upper())), None)
            if hit:
                point = hit["id"]
                break
    r = council_post(f"{api}/getCollectionDays",
                     {"pointId": point, "pointType": "PointAddress", "councilId": "1"}, hdr)
    out = {}
    for svc in r.json().get("activeServices", []):
        name = svc.get("serviceName", "Bin").strip().title()
        if "bin" not in name.lower():
            name += " bin"
        for sch in svc.get("serviceSchedules", []):
            if sch.get("state") == "Complete":
                continue
            ds = sch.get("currentScheduledDate") or sch.get("originalScheduledDate")
            if not ds:
                continue
            d = datetime.fromisoformat(ds.replace("Z", "+00:00")).date()
            if d >= today and (name not in out or d < out[name]):
                out[name] = d
    return sorted((d, n) for n, d in out.items()) or None


@lru_cache(maxsize=None)
def next_bins(today):
    """Next collection per bin: live from the council, else from config.json."""
    try:
        live = council_bins(today)
        if live:
            return live
    except Exception as exc:
        print("council bin lookup failed, using config:", exc, file=sys.stderr)
    out = []
    for b in CONFIG["bins"]:
        first = date.fromisoformat(b["first_date"])
        step = timedelta(weeks=b["every_weeks"])
        d = first
        if d < today:
            d += step * math.ceil((today - d) / step)
        out.append((d, b["name"]))
    out.sort()
    return out


# ------------------------------------------------------------ extras

UA = {"User-Agent": "Kindle-Dashboard (github.com/dylanbaker2/Kindle-Dashboard)"}


def word_of_the_day(today):
    words = json.loads((ROOT / "words.json").read_text())
    return words[today.toordinal() % len(words)]


def on_this_day(today):
    """A short 'on this day' event from Wikipedia's featured list."""
    if os.environ.get("DEMO"):
        return {"year": 1964, "text": "NASA launched Mariner 4, which sent back the first close-up photos of Mars."}
    events, last_err = [], None
    for base in ("https://api.wikimedia.org/feed/v1/wikipedia/en", "https://en.wikipedia.org/api/rest_v1/feed"):
        try:
            r = requests.get(f"{base}/onthisday/selected/{today:%m}/{today:%d}", headers=UA, timeout=20)
            r.raise_for_status()
            events = [e for e in r.json().get("selected", []) if e.get("text") and e.get("year")]
            break
        except Exception as exc:
            last_err = exc
    else:
        raise last_err
    if not events:
        return None
    short = [e for e in events if len(e["text"]) <= 110] or events
    pick = short[today.toordinal() % len(short)]  # same pick all day
    return {"year": pick["year"], "text": pick["text"].strip()}


def quote_of_the_day():
    if os.environ.get("DEMO"):
        return {"q": "The important thing is not to stop questioning.", "a": "Albert Einstein"}
    r = requests.get("https://zenquotes.io/api/today", headers=UA, timeout=20)
    r.raise_for_status()
    q = r.json()[0]
    return {"q": q["q"].strip(), "a": q["a"].strip()}


def apod():
    """NASA's Astronomy Picture of the Day as a greyscale image, plus its title and credit."""
    if os.environ.get("APOD_FILE"):  # offline previews
        return Image.open(os.environ["APOD_FILE"]), "Preview picture", "NASA"
    key = os.environ.get("NASA_API_KEY") or "DEMO_KEY"
    r = requests.get("https://api.nasa.gov/planetary/apod", params={"api_key": key, "thumbs": "true"}, timeout=30)
    r.raise_for_status()
    info = r.json()
    url = info.get("url") if info.get("media_type") == "image" else info.get("thumbnail_url")
    if not url:
        raise ValueError("no picture today (probably a video without a thumbnail)")
    img = requests.get(url, headers=UA, timeout=60)
    img.raise_for_status()
    credit = " ".join((info.get("copyright") or "NASA").split())
    return Image.open(BytesIO(img.content)), info.get("title", "").strip(), credit


SYNODIC = 29.530588853
NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=ZoneInfo("UTC"))


def moon(now):
    """Moon phase name, fraction lit, and whether it's waxing."""
    age = ((now - NEW_MOON).total_seconds() / 86400) % SYNODIC
    lit = (1 - math.cos(2 * math.pi * age / SYNODIC)) / 2
    names = ["New moon", "Waxing crescent", "First quarter", "Waxing gibbous",
             "Full moon", "Waning gibbous", "Last quarter", "Waning crescent"]
    name = names[int((age / SYNODIC) * 8 + 0.5) % 8]
    return name, lit, age < SYNODIC / 2


def draw_moon(d, cx, cy, r, lit, waxing, light=WHITE, dark=58, outline=WHITE):
    """Moon with the right amount lit: waxing is lit on the right (UK view)."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=dark)
    k = 1 - 2 * lit  # terminator position: 1 = new, -1 = full
    for i in range(int(-r), int(r) + 1):
        w = math.sqrt(max(r * r - i * i, 0))
        if waxing:
            x0, x1 = cx + k * w, cx + w
        else:
            x0, x1 = cx - w, cx - k * w
        if x1 > x0:
            d.line([x0, cy + i, x1, cy + i], fill=light)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=outline, width=max(2, round(r / 12)))


def is_night(now):
    n = CONFIG.get("night")
    if not n or os.environ.get("FORCE_DAY"):
        return False
    if os.environ.get("FORCE_NIGHT"):
        return True
    start, end = (time.fromisoformat(n[k]) for k in ("start", "end"))
    t = now.time()
    return t >= start or t < end if start > end else start <= t < end


# ------------------------------------------------------------------ draw

BIN_SHADES = {"black": BLACK, "blue": 150, "brown": 85, "green": 190, "grey": 120, "gray": 120}


def px(v):
    return round(v * S)


def fit(d, text, f, max_w):
    if d.textlength(text, font=f) <= max_w:
        return text
    while text and d.textlength(text + "…", font=f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def fit_size(d, text, family, weight, size, max_w, smallest=20):
    """Largest font size (up to `size`) at which `text` fits in max_w."""
    while size > smallest and d.textlength(text, font=font(family, weight, size)) > max_w:
        size -= 2
    return font(family, weight, size)


def wrap(d, text, f, max_w, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if d.textlength(test, font=f) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit(d, lines[-1] + " …", f, max_w) if not lines[-1].endswith("…") else lines[-1]
        if not lines[-1].endswith("…"):
            lines[-1] = fit(d, lines[-1], f, d.textlength(lines[-1], font=f) - 1)
    return lines


def tracked_width(d, text, f, track):
    return sum(d.textlength(c, font=f) for c in text) + track * max(len(text) - 1, 0)


def tracked(d, x, y, text, f, fill, track=0.15, anchor="l"):
    """Text with letter spacing (track is a fraction of the font size), on a baseline."""
    t = track * f.size
    if anchor == "r":
        x -= tracked_width(d, text, f, t)
    elif anchor == "m":
        x -= tracked_width(d, text, f, t) / 2
    for c in text:
        d.text((x, y), c, font=f, fill=fill, anchor="ls")
        x += d.textlength(c, font=f) + t


def text(d, x, y, s, f, fill, anchor="ls"):
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def bin_glyph(d, cx, cy, h, shade, outline):
    """Wheelie bin: body, lid and wheel."""
    w = h * 0.62
    lw = max(2, round(h / 22))
    body = [(cx - w / 2, cy - h * 0.32), (cx + w / 2, cy - h * 0.32),
            (cx + w * 0.42, cy + h * 0.42), (cx - w * 0.42, cy + h * 0.42)]
    d.polygon(body, fill=shade, outline=outline, width=lw)
    d.rounded_rectangle([cx - w * 0.58, cy - h * 0.46, cx + w * 0.58, cy - h * 0.34], radius=lw, fill=outline)
    r = h * 0.09
    d.ellipse([cx + w * 0.3 - r, cy + h * 0.42 - r, cx + w * 0.3 + r, cy + h * 0.42 + r], fill=WHITE, outline=outline, width=lw)


def greeting(now):
    h = now.hour
    return "Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 18 else "Good evening"


def rain_outlook(weather, now):
    """Condition label plus a hint like 'clearing by 2pm' or 'rain from 6pm'."""
    cur = weather["current"]
    label, kind = WMO.get(cur["weather_code"], ("", "cloud"))
    times = weather["hourly"]["time"]
    codes = weather["hourly"]["weather_code"]
    probs = weather["hourly"]["precipitation_probability"]
    start = next((i for i, t in enumerate(times) if datetime.fromisoformat(t).replace(tzinfo=TZ) >= now.replace(minute=0, second=0, microsecond=0)), 0)
    nxt = list(range(start, min(start + 12, len(times))))

    def wet(i):
        return WMO.get(codes[i], ("", ""))[1] in ("rain", "snow", "storm") or (probs[i] or 0) >= 60

    def hour(i):
        return datetime.fromisoformat(times[i]).strftime("%-I%p").lower()

    if kind in ("rain", "snow", "storm"):
        dry = next((i for i in nxt[1:] if not wet(i)), None)
        hint = f"clearing by {hour(dry)}" if dry else "all day"
    else:
        rain = next((i for i in nxt[1:] if wet(i)), None)
        hint = f"rain from {hour(rain)}" if rain else ("staying dry" if probs[nxt[0]] is not None else "")
    return (f"{label}, {hint}" if hint else label), [probs[i] or 0 for i in nxt], [times[i] for i in nxt]


def left_panel(d, now, weather):
    PANEL = px(540)
    P = px(52)
    d.rectangle([0, 0, PANEL, H], fill=BLACK)
    inner = PANEL - 2 * P
    mono_b = lambda s: font("JetBrainsMono", "Bold", s)
    mono = lambda s: font("JetBrainsMono", "Medium", s)

    tracked(d, P, px(68), f"{greeting(now).upper()} · WK {now.isocalendar().week}", mono_b(20), 150, 0.2)
    day = now.strftime("%A").upper()
    text(d, P - px(3), px(166), day, fit_size(d, day, "BigShoulders", "Black", 104, inner), WHITE)
    text(d, P, px(216), now.strftime("%-d %B %Y").upper(), font("BigShoulders", "SemiBold", 46), 205)
    for x in range(P, PANEL - P, px(16)):  # dashed rule
        d.line([x, px(244), min(x + px(10), PANEL - P), px(244)], fill=102, width=px(2))

    if not weather:
        text(d, P, px(320), "Weather unavailable", font("Inter", "Medium", 34), 150)
    else:
        cur, daily = weather["current"], weather["daily"]
        _, kind = WMO.get(cur["weather_code"], ("", "cloud"))
        draw_icon(d, kind, P + px(50), px(322), px(108), fill=WHITE, bg=BLACK)
        stats = [f"H {round(daily['temperature_2m_max'][0])}° / L {round(daily['temperature_2m_min'][0])}°",
                 f"WIND {round(cur['wind_speed_10m'])} MPH",
                 f"FEELS {round(cur['apparent_temperature'])}°"]
        sw = max(d.textlength(s, font=mono(19)) for s in stats)
        for i, s in enumerate(stats):
            text(d, PANEL - P, px(300 + 30 * i), s, mono(19), 187, anchor="rs")
        temp = f"{round(cur['temperature_2m'])}°"
        tx = P + px(124)
        text(d, tx, px(378), temp, fit_size(d, temp, "BigShoulders", "ExtraBold", 150, PANEL - P - sw - px(18) - tx, 60), WHITE)

        line, probs, times = rain_outlook(weather, now)
        f = font("Inter", "SemiBold", 30)
        text(d, P, px(424), fit(d, line, f, inner), f, WHITE)

        # chance of rain over the next 12 hours
        tracked(d, P, px(468), "CHANCE OF RAIN · NEXT 12 HRS", mono_b(16), 150, 0.18)
        top, base = px(484), px(546)
        n = max(len(probs), 1)
        gap = px(6)
        bw = (inner - gap * (n - 1)) / n
        for i, p in enumerate(probs):
            x0 = P + i * (bw + gap)
            h = max(px(4), p / 100 * (base - top))
            d.rounded_rectangle([x0, base - h, x0 + bw, base], radius=px(4), fill=WHITE if p >= 50 else 136)
            d.rectangle([x0, base - min(h, px(4)), x0 + bw, base], fill=WHITE if p >= 50 else 136)
            if i % 3 == 0:
                text(d, x0 + bw / 2, px(570), datetime.fromisoformat(times[i]).strftime("%H"), mono(15), 150, anchor="ms")
        d.line([P, base + px(1), PANEL - P, base + px(1)], fill=119, width=px(2))

        # three-day outlook tiles
        gap = px(12)
        tw = (inner - 2 * gap) / 3
        ty, th = px(592), px(178)
        for i in range(1, 4):
            x0 = P + (i - 1) * (tw + gap)
            cx = x0 + tw / 2
            d.rounded_rectangle([x0, ty, x0 + tw, ty + th], radius=px(18), fill=38)
            tracked(d, cx, ty + px(36), date.fromisoformat(daily["time"][i]).strftime("%a").upper(), mono_b(18), WHITE, 0.12, "m")
            _, k = WMO.get(daily["weather_code"][i], ("", "cloud"))
            draw_icon(d, k, cx, ty + px(80), px(62), fill=WHITE, bg=38)
            hi = f"{round(daily['temperature_2m_max'][i])}°"
            lo = f" {round(daily['temperature_2m_min'][i])}°"
            tf = font("BigShoulders", "ExtraBold", 34)
            hw, lw = d.textlength(hi, font=tf), d.textlength(lo, font=tf)
            text(d, cx - (hw + lw) / 2, ty + px(144), hi, tf, WHITE)
            text(d, cx - (hw + lw) / 2 + hw, ty + px(144), lo, tf, 150)
            text(d, cx, ty + px(166), f"RAIN {daily['precipitation_probability_max'][i] or 0}%", mono(15), 187, anchor="ms")

        sr = datetime.fromisoformat(daily["sunrise"][0]).strftime("%H:%M")
        ss = datetime.fromisoformat(daily["sunset"][0]).strftime("%H:%M")
        text(d, P, H - px(44), f"↑ {sr}  ↓ {ss}", mono(18), 187)

    name, lit, waxing = moon(now)
    label = f"{name.upper()} {round(lit * 100)}%"
    lx = PANEL - P - d.textlength(label, font=mono(18))
    text(d, PANEL - P, H - px(44), label, mono(18), 187, anchor="rs")
    draw_moon(d, lx - px(26), H - px(50), px(14), lit, waxing)


def bin_card(d, today, X0, X1, y):
    bins = next_bins(today)
    if not bins:
        return y
    first_day = bins[0][0]
    soon = [n for dd, n in bins if dd == first_day]
    days = (first_day - today).days
    urgent = days <= 1
    ch = px(150)
    bw = px(4)
    block = px(150)
    bg, fg, sub_fg = (BLACK, WHITE, 190) if urgent else (WHITE, BLACK, 68)
    d.rounded_rectangle([X0, y, X1, y + ch], radius=px(22), fill=bg, outline=BLACK, width=bw)
    # countdown block on the right (white when the card itself is black)
    blk = WHITE if urgent else BLACK
    d.rounded_rectangle([X1 - block, y, X1, y + ch], radius=px(22), fill=blk)
    d.rectangle([X1 - block, y, X1 - block + px(24), y + ch], fill=blk)
    if urgent:
        d.rounded_rectangle([X1 - block, y, X1, y + ch], radius=px(22), outline=BLACK, width=bw)
    bc = X1 - block / 2
    on = BLACK if urgent else WHITE
    big, small = ("NOW", "TODAY") if days == 0 else (str(days), "DAY" if days == 1 else "DAYS")
    text(d, bc, y + px(100), big, font("BigShoulders", "Black", 96 if days else 64), on, anchor="ms")
    tracked(d, bc, y + px(128), small, font("JetBrainsMono", "Bold", 18), on, 0.16, "m")

    gx = X0 + px(58)
    for j, n in enumerate(soon[:2]):
        shade = BIN_SHADES.get(n.split()[0].lower(), 120)
        bin_glyph(d, gx + j * px(40), y + ch / 2 + px(4), px(80), shade, WHITE if urgent else BLACK)
    tx = X0 + px(118 + 40 * (len(soon[:2]) - 1))
    maxw = X1 - block - px(24) - tx
    later = [f"{n.lower()} on {dd.strftime('%a %-d %b')}" for dd, n in bins if dd != first_day][:1]
    then = ("then " + later[0]) if later else ""
    if days == 0:
        label, sub = "COLLECTION TODAY", "Out by 7am" + (f" · {then}" if then else "")
    elif days == 1:
        label, sub = "COLLECTION TOMORROW", "Put it out tonight" + (f" · {then}" if then else "")
    else:
        label, sub = f"NEXT COLLECTION · {first_day.strftime('%a %-d %b').upper()}", then.capitalize()
    tracked(d, tx, y + px(48), label, font("JetBrainsMono", "Bold", 18), sub_fg, 0.16)
    names = " + ".join(soon).upper()
    text(d, tx, y + px(102), names, fit_size(d, names, "BigShoulders", "Black", 56, maxw, 30), fg)
    if sub:
        f = font("Inter", "Regular", 22)
        text(d, tx, y + px(132), fit(d, sub, f, maxw), f, sub_fg)
    return y + ch


def calendar_list(d, today, now, X0, X1, y, bottom, show_count=True):
    mono_b = font("JetBrainsMono", "Bold", 24)
    events, err = [], None
    try:
        events = get_events(today)
    except Exception as exc:
        print("calendar failed:", exc, file=sys.stderr)
        err = "Couldn't load calendar"
    text(d, X0, y + px(40), "COMING UP", font("BigShoulders", "Black", 52), BLACK)
    if events and show_count:
        n = len(events)
        tracked(d, X1, y + px(40), f"{n} EVENT{'S' if n != 1 else ''} THIS WEEK", font("JetBrainsMono", "Medium", 18), 85, 0.05, "r")
    y += px(52)
    d.rectangle([X0, y, X1, y + px(4)], fill=BLACK)
    y += px(4)
    if not events:
        msg = err or ("No calendar linked yet" if not os.environ.get("CALENDAR_URLS") and not os.environ.get("DEMO")
                      else "Nothing on this week. Enjoy it.")
        text(d, X0, y + px(56), msg, font("Inter", "Medium", 30), MID)
        return
    row = px(66)
    title_f = font("Inter", "Medium", 28)
    current = None
    for i, ev in enumerate(events):
        last_fits = y + row * 2 <= bottom
        if not last_fits and i < len(events) - 1 or y + row > bottom or i >= CONFIG["max_events"]:
            text(d, X0 + px(224), y + px(44), f"+ {len(events) - i} more this week", font("Inter", "Medium", 26), MID)
            break
        mid = y + row / 2
        if ev["day"] != current:
            current = ev["day"]
            is_today = current == today
            lbl = "TODAY" if is_today else ("TMRW" if current == today + timedelta(days=1) else current.strftime("%a").upper())
            pf = font("JetBrainsMono", "Bold", 17)
            d.rounded_rectangle([X0, mid - px(16), X0 + px(92), mid + px(16)], radius=px(16),
                                fill=BLACK if is_today else WHITE, outline=BLACK, width=px(2))
            text(d, X0 + px(46), mid + px(6), lbl, pf, WHITE if is_today else BLACK, anchor="ms")
        if ev["all_day"]:
            text(d, X0 + px(116), mid + px(6), "ALL DAY", font("JetBrainsMono", "Bold", 17), DARK)
        else:
            text(d, X0 + px(116), mid + px(9), ev["start"].strftime("%H:%M"), mono_b, BLACK)
        happening = not ev["all_day"] and ev["start"] <= now and (ev["end"] is None or ev["end"] > now)
        title = ev["title"] + ("  · now" if happening else "")
        text(d, X0 + px(224), mid + px(10), fit(d, title, title_f, X1 - X0 - px(224)), title_f, BLACK)
        y += row
        d.line([X0, y, X1, y], fill=187, width=1)


def cards(img, d, today, X0, X1, top, bottom):
    gap = px(20)
    cw = (X1 - X0 - gap) / 2
    pad = px(26)
    label_f = font("JetBrainsMono", "Bold", 16)
    big_f = font("BigShoulders", "ExtraBold", 50)
    body_f = font("Inter", "Regular", 20)
    lh = px(27)

    # word of the day
    x0, x1 = X0, X0 + cw
    d.rounded_rectangle([x0, top, x1, bottom], radius=px(22), fill=235)
    w = word_of_the_day(today)
    tracked(d, x0 + pad, top + px(42), "WORD OF THE DAY", label_f, 68, 0.16)
    text(d, x0 + pad, top + px(92), w["word"], fit_size(d, w["word"], "BigShoulders", "ExtraBold", 50, cw - 2 * pad, 26), BLACK)
    text(d, x0 + pad, top + px(118), w["type"], font("JetBrainsMono", "Medium", 16), 85)
    for i, ln in enumerate(wrap(d, w["meaning"], body_f, cw - 2 * pad, 2)):
        text(d, x0 + pad, top + px(150) + i * lh, ln, body_f, BLACK)

    # on this day: hatched card with a black border
    x0, x1 = X0 + cw + gap, X1
    box = [round(x0), top, round(x1), bottom]
    hatch = Image.new("L", (box[2] - box[0], box[3] - box[1]), WHITE)
    hd = ImageDraw.Draw(hatch)
    step = px(20)
    for k in range(-hatch.height, hatch.width, step):
        hd.line([k, hatch.height, k + hatch.height, 0], fill=238, width=px(10))
    mask = Image.new("L", hatch.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, hatch.width - 1, hatch.height - 1], radius=px(22), fill=255)
    img.paste(hatch, (box[0], box[1]), mask)
    d.rounded_rectangle(box, radius=px(22), outline=BLACK, width=px(3))
    tracked(d, x0 + pad, top + px(42), "ON THIS DAY", label_f, 68, 0.16)
    fact = None
    try:
        fact = on_this_day(today)
    except Exception as exc:
        print("on this day failed:", exc, file=sys.stderr)
    if fact:
        text(d, x0 + pad, top + px(92), str(fact["year"]), big_f, BLACK)
        for i, ln in enumerate(wrap(d, fact["text"], body_f, cw - 2 * pad, 3)):
            text(d, x0 + pad, top + px(124) + i * lh, ln, body_f, BLACK)
    else:
        text(d, x0 + pad, top + px(92), "—", big_f, BLACK)
        text(d, x0 + pad, top + px(124), "Couldn't load today's fact", body_f, MID)


def arrow(d, x0, x1, cy, fill, width):
    """Horizontal arrow from x0 to x1 (the fonts don't have arrow characters)."""
    head = px(10) * (1 if x1 > x0 else -1)
    d.line([x0, cy, x1, cy], fill=fill, width=width)
    d.line([(x1 - head, cy - abs(head)), (x1, cy), (x1 - head, cy + abs(head))], fill=fill, width=width, joint="curve")


def checklist_button(d, X1, y):
    """Black pill at the right of the COMING UP header; returns its tap area."""
    f = font("JetBrainsMono", "Bold", 19)
    label = "TODAY'S CHECKLIST"
    lw = tracked_width(d, label, f, 0.08 * f.size)
    bw, bh = lw + px(56) + px(44), px(54)
    x0, y0 = X1 - bw, y - px(6)
    d.rounded_rectangle([x0, y0, X1, y0 + bh], radius=bh / 2, fill=BLACK)
    d.rounded_rectangle([x0 + px(22), y0 + (bh - px(20)) / 2, x0 + px(42), y0 + (bh + px(20)) / 2], radius=px(4), outline=WHITE, width=px(3))
    tracked(d, x0 + px(56), y0 + bh / 2 + px(7), label, f, WHITE, 0.08)
    arrow(d, x0 + px(56) + lw + px(10), x0 + px(56) + lw + px(30), y0 + bh / 2, WHITE, px(3))
    # generous tap area: the whole header row to the right of "COMING UP"
    return [x0 - px(40), y - px(30), X1 + px(56), y0 + bh + px(16)]


def render_day(now, weather, with_button=False):
    today = now.date()
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    left_panel(d, now, weather)

    X0, X1 = px(540 + 56), W - px(56)
    y = bin_card(d, today, X0, X1, px(48)) + px(28)
    card_bottom = H - px(68)
    card_top = card_bottom - px(200)
    calendar_list(d, today, now, X0, X1, y, card_top - px(24), show_count=not with_button)
    button = checklist_button(d, X1, y) if with_button else None
    cards(img, d, today, X0, X1, card_top, card_bottom)
    tracked(d, X1, H - px(36), f"LAST UPDATED {now:%H:%M}", font("JetBrainsMono", "Medium", 15), 119, 0.05, "r")
    return img, button


# -------------------------------------------------------------- checklist

def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:40] or "task"


def checklist_tasks(now):
    """Today's tasks as two lists: every-day habits, and today's study/chores (+ bins)."""
    cfg = CONFIG.get("checklist", {})
    today = now.date()
    daily = list(cfg.get("every_day", []))
    extra = list(cfg.get("days", {}).get(now.strftime("%A"), []))
    if cfg.get("bins_reminder"):
        bins = next_bins(today)
        tomorrow = [n for dd, n in bins if dd == today + timedelta(days=1)]
        if tomorrow:
            names = " + ".join(n.lower() for n in tomorrow)
            extra.append({"task": f"Put the {names} out", "note": "Collection tomorrow morning", "id": "bins-out"})
    seen = set()
    out = []
    for col in (daily, extra):
        rows = []
        for t in col:
            i = t.get("id") or slug(t["task"])
            while i in seen:
                i += "-2"
            seen.add(i)
            rows.append({"id": i, "task": t["task"], "note": t.get("note", "")})
        out.append(rows)
    return out


def checkbox(d, x, y, size, done):
    lw = px(5)
    if done:
        d.rounded_rectangle([x, y, x + size, y + size], radius=px(12), fill=BLACK)
        d.line([(x + size * 0.24, y + size * 0.52), (x + size * 0.43, y + size * 0.71), (x + size * 0.77, y + size * 0.3)],
               fill=WHITE, width=px(8), joint="curve")
    else:
        d.rounded_rectangle([x, y, x + size, y + size], radius=px(12), outline=BLACK, width=lw)


def draw_task(d, box, t, done):
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=WHITE)
    size = px(64)
    mid = (y0 + y1) / 2
    checkbox(d, x0, mid - size / 2, size, done)
    tx = x0 + size + px(30)
    maxw = x1 - tx - px(8)
    tf = fit_size(d, t["task"], "Inter", "SemiBold", 38, maxw, 26)
    fg, sub = (150, 170) if done else (BLACK, 85)
    base = mid + (px(2) if t["note"] else px(14))
    text(d, tx, base, t["task"], tf, fg)
    if done:
        tw = d.textlength(t["task"], font=tf)
        d.line([tx - px(4), base - px(11), tx + tw + px(4), base - px(11)], fill=fg, width=px(4))
    if t["note"]:
        nf = font("JetBrainsMono", "Medium", 21)
        text(d, tx, base + px(36), fit(d, t["note"].upper(), nf, maxw), nf, sub)
    d.line([x0, y1 - 1, x1, y1 - 1], fill=210, width=px(2))


def render_checklist(now, cols, done=frozenset()):
    """Full-screen checklist. Returns the image, each task's box and the back button's box."""
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    P = px(56)
    text(d, P - px(3), px(128), "TODAY'S CHECKLIST", font("BigShoulders", "Black", 100), BLACK)
    tracked(d, P, px(176), f"{now:%A %-d %B}".upper() + " · TAP A TASK TO TICK IT · RESETS EACH DAY",
            font("JetBrainsMono", "Medium", 19), 85, 0.1)

    # back button, top right
    f = font("JetBrainsMono", "Bold", 22)
    label = "DASHBOARD"
    lw = tracked_width(d, label, f, 0.08 * f.size)
    bw, bh = lw + px(64) + px(44), px(84)
    bx1, by0 = W - P, px(54)
    d.rounded_rectangle([bx1 - bw, by0, bx1, by0 + bh], radius=bh / 2, fill=BLACK)
    lx = bx1 - bw + px(32) + px(44)
    arrow(d, lx - px(16), lx - px(42), by0 + bh / 2, WHITE, px(4))
    tracked(d, lx, by0 + bh / 2 + px(8), label, f, WHITE, 0.08)
    back = [bx1 - bw - px(40), 0, W, by0 + bh + px(30)]

    d.rectangle([P, px(204), W - P, px(208)], fill=BLACK)

    gap = px(64)
    cw = (W - 2 * P - gap) / 2
    top, bottom = px(232), H - px(40)
    rows = max(5, max(len(c) for c in cols))
    rh = (bottom - top - px(44)) / rows
    boxes = {}
    heads = ["EVERY DAY", now.strftime("%A").upper() + " ONLY"]
    for ci, col in enumerate(cols):
        x0 = P + ci * (cw + gap)
        x1 = x0 + cw
        tracked(d, x0, top + px(26), heads[ci], font("JetBrainsMono", "Bold", 20), 68, 0.18)
        if not col:
            msg = "Day off. Nothing else today." if now.strftime("%A") == "Saturday" else "Nothing else today."
            text(d, x0, top + px(44) + rh / 2 + px(12), msg, font("Inter", "Medium", 34), MID)
        for ri, t in enumerate(col):
            y0 = top + px(44) + ri * rh
            box = [round(x0), round(y0), round(x1), round(y0 + rh)]
            draw_task(d, box, t, t["id"] in done)
            boxes[t["id"]] = box
    return img, boxes, back


def rot_box(box, rot):
    """A box drawn in landscape, in the coordinates of the rotated (Kindle) image."""
    x0, y0, x1, y1 = (round(max(0, box[0])), round(max(0, box[1])), round(min(W, box[2])), round(min(H, box[3])))
    rot %= 360
    if rot == 90:      # PIL rotates anticlockwise: (x, y) -> (y, W - x)
        return [y0, W - x1, y1, W - x0]
    if rot == 180:
        return [W - x1, H - y1, W - x0, H - y0]
    if rot == 270:
        return [H - y1, x0, H - y0, x1]
    return [x0, y0, x1, y1]


def render_night(now):
    """After bedtime: NASA's picture of the day, full screen, with the time, moon and a quote."""
    pic, title, credit = apod()
    pic = ImageOps.exif_transpose(pic).convert("L")
    pic = ImageOps.fit(pic, (W, H), Image.LANCZOS)
    pic = ImageOps.autocontrast(pic, cutoff=1)
    img = pic.point(lambda v: round(255 * (v / 255) ** 0.85))  # e-ink looks darker, so lift the mids a bit

    # fade to black behind the time at the top
    fade = Image.new("L", (W, px(230)), 0)
    fd = ImageDraw.Draw(fade)
    for yy in range(fade.height):
        fd.line([0, yy, W, yy], fill=round(235 * (1 - yy / fade.height) ** 1.4))
    img.paste(0, (0, 0, W, fade.height), fade)
    d = ImageDraw.Draw(img)
    P = px(52)

    text(d, P, px(100), now.strftime("%H:%M"), font("BigShoulders", "ExtraBold", 84), WHITE)
    text(d, P, px(134), now.strftime("%A %-d %B"), font("Inter", "Regular", 24), 205)
    name, lit, waxing = moon(now)
    r = px(28)
    draw_moon(d, W - P - r, px(74), r, lit, waxing)
    text(d, W - P - 2 * r - px(18), px(72), name, font("Inter", "Bold", 24), WHITE, anchor="rs")
    text(d, W - P - 2 * r - px(18), px(100), f"{round(lit * 100)}% lit", font("Inter", "Regular", 20), 205, anchor="rs")

    # caption band
    band = H - px(170)
    d.rectangle([0, band, W, H], fill=BLACK)
    d.rectangle([0, band, W, band + px(2)], fill=WHITE)
    qw = px(470)
    label_f = font("JetBrainsMono", "Bold", 18)
    tracked(d, P, H - px(124), "ASTRONOMY PICTURE OF THE DAY", label_f, 205, 0.14)
    tf = fit_size(d, title or "Today's picture", "BigShoulders", "ExtraBold", 46, W - 2 * P - qw - px(48), 28)
    text(d, P, H - px(74), fit(d, title or "Today's picture", tf, W - 2 * P - qw - px(48)), tf, WHITE)
    cf = font("Inter", "Regular", 20)
    text(d, P, H - px(40), fit(d, f"Image credit: {credit}", cf, W - 2 * P - qw - px(48)), cf, 205)

    q = None
    try:
        q = quote_of_the_day()
    except Exception as exc:
        print("quote failed:", exc, file=sys.stderr)
    if q:
        tracked(d, W - P, H - px(124), "QUOTE", label_f, 205, 0.14, "r")
        qf = font("Inter", "Regular", 22)
        lines = wrap(d, f"“{q['q']}”", qf, qw, 2)
        for i, ln in enumerate(lines):
            text(d, W - P, H - px(92) + i * px(29), ln, qf, WHITE, anchor="rs")
        text(d, W - P, H - px(30), q["a"], font("Inter", "Regular", 18), 205, anchor="rs")

    # Kindle shows 16 greys: dither so the photo keeps its detail
    pal = Image.new("P", (1, 1))
    pal.putpalette([v for g in range(16) for v in (g * 17,) * 3] + [0] * 3 * 240)
    return img.convert("RGB").quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG).convert("L")


def render(out_path):
    now = datetime.now(TZ)
    if os.environ.get("NOW"):  # previews at a set time, e.g. NOW=2026-11-28T08:15
        now = datetime.fromisoformat(os.environ["NOW"]).replace(tzinfo=TZ)
    rot = CONFIG["screen"].get("rotate", 0) if not os.environ.get("NO_ROTATE") else 0
    turn = lambda im: im.rotate(rot, expand=True) if rot else im
    base = out_path[:-4] if out_path.endswith(".png") else out_path

    img, button = None, None
    if is_night(now):
        try:
            img = render_night(now)
        except Exception as exc:
            print("night picture failed, showing the dashboard:", exc, file=sys.stderr)
    night = img is not None
    if img is None:
        weather = None
        try:
            weather = get_weather()
        except Exception as exc:
            print("weather failed:", exc, file=sys.stderr)
        img, button = render_day(now, weather, with_button=bool(CONFIG.get("checklist")))
    sw, sh = turn(img).size
    turn(img).save(out_path, optimize=True)
    print("saved", out_path)

    # the checklist page, one picture per task (ticked and not), and a map of where to tap.
    # The Kindle keeps the ticks itself; these only change when the day or the task list does.
    lines = [f"date {now:%Y-%m-%d}", f"screen {sw} {sh}"]
    files = {}
    if button and not night:
        cols = checklist_tasks(now)
        ids = [t["id"] for c in cols for t in c]
        page, boxes, back = render_checklist(now, cols)
        ticked, _, _ = render_checklist(now, cols, done=frozenset(ids))
        page_r, ticked_r = turn(page), turn(ticked)
        b = rot_box(button, rot)
        lines.append(f"dash button checklist {b[0]} {b[1]} {b[2] - b[0]} {b[3] - b[1]}")
        b = rot_box(back, rot)
        lines.append(f"list back dashboard {b[0]} {b[1]} {b[2] - b[0]} {b[3] - b[1]}")
        files["checklist.png"] = page_r
        for i in ids:
            b = rot_box(boxes[i], rot)
            lines.append(f"list task {i} {b[0]} {b[1]} {b[2] - b[0]} {b[3] - b[1]}")
            files[f"{i}-todo.png"] = page_r.crop(b)
            files[f"{i}-done.png"] = ticked_r.crop(b)
    data = {}
    for name, im in files.items():
        buf = BytesIO()
        im.save(buf, "PNG", optimize=True)
        data[name] = buf.getvalue()
    h = hashlib.sha1("\n".join(lines).encode())
    for name in sorted(data):
        h.update(name.encode() + data[name])
    lines.insert(1, f"version {h.hexdigest()[:12]}")
    for name, blob in data.items():
        Path(f"{base}-{name}").write_bytes(blob)
    Path(f"{base}.txt").write_text("\n".join(lines) + "\n")
    print("saved", f"{base}.txt", "and", len(data), "checklist pictures")


if __name__ == "__main__":
    render(sys.argv[1] if len(sys.argv) > 1 else "dashboard.png")
