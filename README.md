# Kindle dashboard

An e-ink dashboard for a jailbroken Kindle Paperwhite (7th gen): the date, Sheffield weather
(with a 12-hour rain chart and 3-day outlook), bin days, upcoming calendar events, a word of the
day, an "on this day" fact and the moon phase. Overnight (times set by `night` in `config.json`)
it switches to NASA's Astronomy Picture of the Day with the time and a quote.

- `generate.py` draws the image (greyscale PNG, 1448×1072 landscape, rotated for the Kindle).
- `.github/workflows/build.yml` rebuilds it every 15 minutes and publishes it with GitHub Pages.
- `kindle/` holds the files that go on the Kindle: a "Dashboard" book in the library starts it,
  and tapping the screen exits back to the normal Kindle.

Settings in `config.json`. Private values are stored as repository secrets:

| Secret | What it is |
|---|---|
| `CALENDAR_URLS` | iCloud public calendar link(s), comma separated |
| `BIN_ADDRESS` | `POSTCODE|house number` for the Sheffield council bin lookup |
| `IMAGE_NAME` | random file name for the published image |
| `NASA_API_KEY` | optional, free from api.nasa.gov; without it the shared `DEMO_KEY` is used, which can hit its limit |

Preview locally: `DEMO=1 python generate.py preview.png`
(add `FORCE_NIGHT=1` for the night screen, or `NOW=2026-11-28T08:15` to pretend it's a set time).

Words of the day are in `words.json`. Fonts: Inter (body), Big Shoulders Display (headings and
numbers) and JetBrains Mono (labels), all under the SIL Open Font License; see `fonts/`.
