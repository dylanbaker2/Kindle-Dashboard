# Kindle dashboard

An e-ink dashboard for a jailbroken Kindle Paperwhite (7th gen): the date, Sheffield weather
(with a 12-hour rain chart and 3-day outlook), bin days, upcoming calendar events, a word of the
day, an "on this day" fact and the moon phase. Overnight (times set by `night` in `config.json`)
it switches to NASA's Astronomy Picture of the Day with the time and a quote.

- `generate.py` draws the image (greyscale PNG, 1448×1072 landscape, rotated for the Kindle).
- `.github/workflows/build.yml` rebuilds it every 15 minutes and publishes it with GitHub Pages.
- `kindle/` holds the files that go on the Kindle: a "Dashboard" book in the library starts it.
  Tapping "Today's checklist" opens the checklist page; tapping anywhere else exits back to the
  normal Kindle.

## Daily checklist

The tasks are in `config.json` under `checklist`: `every_day` (left column) and `days` (right
column, by weekday). Each task has a `task` and an optional `note` (e.g. a time). With
`bins_reminder` on, "Put the … bin out" appears the day before a collection.

Next to the dashboard image, the build publishes `<name>-checklist.png` (the page),
`<name>-<task>-todo.png` / `-done.png` (each row, unticked and ticked) and `<name>.txt`, a map of
where everything is on screen. The Kindle downloads the pictures only when the map's `version`
changes (a new day or new tasks), keeps the ticks itself in `dashboard/ticks/<date>`, and draws a
row's ticked or unticked picture when you tap it, so ticking is instant and needs no internet.

On the checklist page, tap a task to tick or untick it, and tap "Dashboard" or any empty space to
go back. It goes back on its own after 5 idle minutes. Overnight there's no checklist, and any
tap exits. Every tap is written to `dashboard/dash.log` with its position; if taps land in the
wrong place, the `TOUCH_*` settings in `config.sh` correct it.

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
