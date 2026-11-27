# Kindle dashboard

An e-ink dashboard for a jailbroken Kindle Paperwhite (7th gen): the date, Sheffield weather,
bin days and upcoming calendar events.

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

Preview locally: `DEMO=1 python generate.py preview.png`
