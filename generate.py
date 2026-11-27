"""Builds the Kindle dashboard image (calendar, bins, weather, date).

Settings live in config.json. Calendar links come from the CALENDAR_URLS
environment variable (one or more iCloud/ICS links, separated by commas)
so they never have to be stored in the code.

Usage:  python generate.py [output.png]
        DEMO=1 python generate.py   -> uses made-up events (for previews)
"""

import json
import math
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text())
TZ = ZoneInfo(CONFIG["timezone"])
SW, SH = CONFIG["screen"]["width"], CONFIG["screen"]["height"]
W, H = max(SW, SH), min(SW, SH)  # we draw in landscape, then rotate for the Kindle
S = H / 1072  # scale factor so the layout works on any Kindle screen

BLACK, DARK, MID, LIGHT, WHITE = 0, 60, 120, 215, 255


def font(weight, size):
    return ImageFont.truetype(str(ROOT / "fonts" / f"Inter-{weight}.otf"), round(size * S))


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
    r = requests.post(f"{api}/getPropertySearch", json={"councilId": "1", "searchQuery": postcode}, headers=hdr, timeout=30)
    r.raise_for_status()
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
    r = requests.post(f"{api}/getCollectionDays",
                      json={"pointId": point, "pointType": "PointAddress", "councilId": "1"}, headers=hdr, timeout=30)
    r.raise_for_status()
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


# ------------------------------------------------------------------ draw

BIN_SHADES = {"black": BLACK, "blue": 150, "brown": 85, "green": 190, "grey": 120, "gray": 120}


def day_label(d, today):
    if d == today:
        return "Today"
    if d == today + timedelta(days=1):
        return "Tomorrow"
    return d.strftime("%a %-d %b")


def fit(d, text, f, max_w):
    if d.textlength(text, font=f) <= max_w:
        return text
    while text and d.textlength(text + "…", font=f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def centred(d, cx, y, text, f, fill):
    d.text((cx - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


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


def drop(d, x, y, size, fill):
    d.polygon([(x, y), (x - size * 0.42, y + size * 0.6), (x + size * 0.42, y + size * 0.6)], fill=fill)
    r = size * 0.42
    d.ellipse([x - r, y + size * 0.6 - r, x + r, y + size * 0.6 + r], fill=fill)


def greeting(now):
    h = now.hour
    return "Good morning" if 5 <= h < 12 else "Good afternoon" if h < 18 else "Good evening"


def render(out_path):
    now = datetime.now(TZ)
    today = now.date()
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    P = round(56 * S)
    PANEL = round(540 * S)

    weather = None
    try:
        weather = get_weather()
    except Exception as exc:
        print("weather failed:", exc, file=sys.stderr)

    # ================= left panel: date + weather, white on black
    d.rectangle([0, 0, PANEL, H], fill=BLACK)
    y = P
    d.text((P, y), greeting(now).upper(), font=font("SemiBold", 26), fill=150)
    d.text((P - 4 * S, y + 34 * S), now.strftime("%A"), font=font("Bold", 104), fill=WHITE)
    d.text((P, y + 160 * S), now.strftime("%-d %B"), font=font("Medium", 46), fill=200)
    y += round(260 * S)
    d.line([P, y, PANEL - P, y], fill=90, width=2)
    y += round(36 * S)

    if weather:
        cur, daily = weather["current"], weather["daily"]
        label, kind = WMO.get(cur["weather_code"], ("", "cloud"))
        draw_icon(d, kind, P + 80 * S, y + 90 * S, 150 * S, fill=WHITE, bg=BLACK)
        d.text((P + 190 * S, y - 8 * S), f"{round(cur['temperature_2m'])}°", font=font("SemiBold", 150), fill=WHITE)
        y += round(200 * S)
        d.text((P, y), label, font=font("SemiBold", 38), fill=WHITE)
        d.text((P, y + 50 * S), f"Feels {round(cur['apparent_temperature'])}° · Wind {round(cur['wind_speed_10m'])} mph",
               font=font("Regular", 28), fill=180)
        y += round(120 * S)

        # three-day outlook in rounded tiles
        gap = 14 * S
        tw = (PANEL - 2 * P - 2 * gap) / 3
        th = 230 * S
        for i in range(1, 4):
            x0 = P + (i - 1) * (tw + gap)
            d.rounded_rectangle([x0, y, x0 + tw, y + th], radius=round(20 * S), fill=35)
            cx = x0 + tw / 2
            dd = date.fromisoformat(daily["time"][i])
            centred(d, cx, y + 16 * S, dd.strftime("%a"), font("SemiBold", 30), WHITE)
            _, k = WMO.get(daily["weather_code"][i], ("", "cloud"))
            draw_icon(d, k, cx, y + 100 * S, 74 * S, fill=WHITE, bg=35)
            centred(d, cx, y + 146 * S, f"{round(daily['temperature_2m_max'][i])}°  {round(daily['temperature_2m_min'][i])}°",
                    font("SemiBold", 30), WHITE)
            rain = f"{daily['precipitation_probability_max'][i] or 0}%"
            rf = font("Regular", 24)
            rw = d.textlength(rain, font=rf) + 20 * S
            drop(d, cx - rw / 2 + 6 * S, y + 188 * S, 18 * S, 170)
            d.text((cx - rw / 2 + 20 * S, y + 186 * S), rain, font=rf, fill=170)
        # sunrise / sunset
        sr = datetime.fromisoformat(daily["sunrise"][0]).strftime("%H:%M")
        ss = datetime.fromisoformat(daily["sunset"][0]).strftime("%H:%M")
        sy = H - P - 30 * S
        draw_icon(d, "sun", P + 16 * S, sy + 16 * S, 30 * S, fill=150, bg=BLACK)
        d.text((P + 46 * S, sy), f"Sunrise {sr}   ·   Sunset {ss}", font=font("Medium", 26), fill=150)
    else:
        d.text((P, y), "Weather unavailable", font=font("Medium", 34), fill=150)

    # ================= right side
    X0, X1 = PANEL + P, W - P
    y = P

    # ---- bin card
    bins = next_bins(today)
    if bins:
        first_day = bins[0][0]
        soon = [n for dd, n in bins if dd == first_day]
        days = (first_day - today).days
        urgent = days <= 1
        bg, fg, sub_fg = (BLACK, WHITE, 190) if urgent else (235, BLACK, DARK)
        ch = round(150 * S)
        d.rounded_rectangle([X0, y, X1, y + ch], radius=round(26 * S), fill=bg)
        # glyph(s)
        gx = X0 + 64 * S
        for j, n in enumerate(soon[:2]):
            shade = BIN_SHADES.get(n.split()[0].lower(), 120)
            bin_glyph(d, gx + j * 46 * S, y + ch / 2 + 4 * S, 92 * S, shade, WHITE if urgent else BLACK)
        names = " + ".join(soon)
        later = [f"{n.replace(' bin', '').lower()} {dd.strftime('%a %-d')}" for dd, n in bins if dd != first_day][:1]
        then = ("then " + ", ".join(later)) if later else ""
        if days == 0:
            title, sub = f"{names} collected today", then.capitalize()
        elif days == 1:
            title, sub = f"{names} out tonight", "Collected tomorrow" + (" · " + then if then else "")
        else:
            title, sub = f"{names} next", first_day.strftime("%a %-d %b") + (" · " + then if then else "")
        tx = X0 + (150 + 46 * (len(soon[:2]) - 1)) * S
        chip_w = 130 * S
        maxw = X1 - tx - chip_w - 30 * S
        d.text((tx, y + 30 * S), fit(d, title, font("Bold", 44), maxw), font=font("Bold", 44), fill=fg)
        d.text((tx, y + 88 * S), fit(d, sub, font("Medium", 28), maxw), font=font("Medium", 28), fill=sub_fg)
        # countdown chip
        cx0 = X1 - chip_w - 20 * S
        d.rounded_rectangle([cx0, y + 20 * S, X1 - 20 * S, y + ch - 20 * S], radius=round(18 * S),
                            fill=WHITE if urgent else BLACK)
        cf = WHITE if not urgent else BLACK
        big = "!" if days == 0 else str(days)
        centred(d, cx0 + chip_w / 2, y + 22 * S, big, font("Bold", 60), cf)
        centred(d, cx0 + chip_w / 2, y + 88 * S, "today" if days == 0 else ("day" if days == 1 else "days"), font("SemiBold", 22), cf)
        y += ch + round(44 * S)

    # ---- calendar
    d.text((X0, y), "Coming up", font=font("Bold", 48), fill=BLACK)
    y += round(78 * S)
    footer_y = H - P - 30 * S
    events = []
    try:
        events = get_events(today)
    except Exception as exc:
        print("calendar failed:", exc, file=sys.stderr)
        d.text((X0, y), "Couldn't load calendar", font=font("Medium", 32), fill=MID)
    if not events and not os.environ.get("CALENDAR_URLS") and not os.environ.get("DEMO"):
        d.text((X0, y), "No calendar linked yet", font=font("Medium", 32), fill=MID)
    elif not events:
        d.text((X0, y), "Nothing on this week. Enjoy it.", font=font("Medium", 32), fill=MID)

    current, shown = None, 0
    row_h = round(58 * S)
    tl_x = X0 + 150 * S  # timeline x
    for ev in events:
        need = row_h + (round(70 * S) if ev["day"] != current else 0)
        if y + need > footer_y - 30 * S or shown >= CONFIG["max_events"]:
            d.text((tl_x + 34 * S, y), f"+ {len(events) - shown} more this week", font=font("Medium", 28), fill=MID)
            break
        if ev["day"] != current:
            current = ev["day"]
            if shown:
                y += round(14 * S)
            lbl = day_label(current, today).upper()
            pf = font("Bold", 24)
            pw = d.textlength(lbl, font=pf) + 36 * S
            is_today = current == today
            d.rounded_rectangle([X0, y, X0 + pw, y + 44 * S], radius=round(22 * S),
                                fill=BLACK if is_today else WHITE, outline=BLACK, width=3)
            d.text((X0 + 18 * S, y + 8 * S), lbl, font=pf, fill=WHITE if is_today else BLACK)
            y += round(62 * S)
        # time | dot on a timeline | title
        t = "All day" if ev["all_day"] else ev["start"].strftime("%H:%M")
        d.text((X0, y + 4 * S), t, font=font("SemiBold", 30 if not ev["all_day"] else 26), fill=BLACK if not ev["all_day"] else DARK)
        d.line([tl_x, y - 8 * S, tl_x, y + row_h - 4 * S], fill=LIGHT, width=round(4 * S))
        r = 9 * S
        happening = (not ev["all_day"] and ev["start"] <= now and (ev["end"] is None or ev["end"] > now))
        d.ellipse([tl_x - r, y + 22 * S - r, tl_x + r, y + 22 * S + r],
                  fill=BLACK if (current == today) else WHITE, outline=BLACK, width=3)
        title = ev["title"] + ("  · now" if happening else "")
        d.text((tl_x + 34 * S, y), fit(d, title, font("Medium", 36), X1 - tl_x - 34 * S), font=font("Medium", 36), fill=BLACK)
        y += row_h
        shown += 1

    # ---- footer
    ff = font("Regular", 24)
    upd = f"Updated {now.strftime('%H:%M')}"
    uw = d.textlength(upd, font=ff)
    ux = X1 - uw
    d.text((ux, footer_y + 2 * S), upd, font=ff, fill=MID)
    # little refresh arrow
    r = 11 * S
    acx, acy = ux - 24 * S, footer_y + 17 * S
    d.arc([acx - r, acy - r, acx + r, acy + r], 40, 330, fill=MID, width=3)
    d.polygon([(acx + r * 0.9, acy - r * 0.9), (acx + r * 1.4, acy - r * 0.1), (acx + r * 0.3, acy - r * 0.2)], fill=MID)

    rot = CONFIG["screen"].get("rotate", 0)
    if rot and not os.environ.get("NO_ROTATE"):
        img = img.rotate(rot, expand=True)
    img.save(out_path, optimize=True)
    print("saved", out_path)


if __name__ == "__main__":
    render(sys.argv[1] if len(sys.argv) > 1 else "dashboard.png")
