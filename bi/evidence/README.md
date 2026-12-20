# Growth Lens dashboards in Evidence

_Synthetic demo data for a fictional bakery. Labels: [Confirmed], [Assumption], [Unknown]._

[Evidence](https://github.com/evidence-dev/evidence) is open-source "BI as code": each page is Markdown with SQL blocks, built into a static site that queries DuckDB in the browser. This folder uses the open-source framework (`@evidence-dev/evidence` 40.x, the last template before Evidence moved to its hosted Evidence Studio). It needs no account and no server.

```bash
make bi        # export the data, cache it, build the static site into bi/evidence/build/
make bi-dev    # the same, with a live dev server on http://localhost:3000
```

Pages (each opens with the synthetic-data notice):

| Page | What it shows |
|---|---|
| This week at a glance | The app's headline figures (from `KpiOverview`), weekly sales vs private label, the promotions in one line |
| Promotions | Who gained and lost by segment (us, the retailer, both), lift against discount, the switching rates |
| The 2027 promotion plan | The events where both sides gain, by segment, with the funding range |
| Data quality | The issue list, POS vs shipments with the rolling 13-week norm, each feed's usual ratio |
| Holidays and weather | Holidays by region for any year to 2035, weekly temperature against normal |

The data comes from `exports/powerbi/growthlens_bi.duckdb` (written by `make powerbi`), so the figures are the same as the app's and the Power BI export's. Source queries are in `sources/growthlens/*.sql`; pages are in `pages/`.

- [Confirmed] The packages install, and Evidence reads the source tables.
- [Confirmed] `make bi` builds all five pages (about 50 s). Each page was opened in a headless browser: the synthetic-data label shows and there are no console errors. The first build downloads DuckDB extensions from extensions.duckdb.org, so it needs internet access.
- [Confirmed] `evidence sources` prints "growthlens_bi ‼ No results returned". That line is about the database file itself, which isn't a query; every table loads. It's harmless.
