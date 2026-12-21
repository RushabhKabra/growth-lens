# Reference data

Real, public data that sits beside the synthetic company data. Nothing here is about a real company.

| File | What | Source and licence | How it gets here |
|---|---|---|---|
| `weather_daily.csv` | Daily mean temperature and precipitation for Toronto, Montréal, Calgary, Vancouver and Halifax since 2014 | Weather data by [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0 | `make weather` (needs internet access to archive-api.open-meteo.com), or the weekly GitHub workflow `.github/workflows/weather.yml`. [Confirmed] Fetched 2026-12-20: 23,685 rows, 2014-01-01 to 2026-12-20, no gaps |

When `weather_daily.csv` is missing, the app uses a synthetic stand-in and says so on every weather figure.

The holiday calendar isn't stored here: it is computed on the fly by `growthlens/calendar.py` with the [`holidays`](https://pypi.org/project/holidays/) package (MIT licence). The M5 calibration keeps only derived numbers, in `growthlens/priors/m5_priors.json`; the raw M5 files go to `data/external/` (ignored by git).
