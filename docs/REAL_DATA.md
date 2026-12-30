# Using real data

Growth Lens comes with a made-up company to explore. A real company's data goes in a folder of its own, outside this code. The two never mix.

## Set up

1. Make the folder. Choose any place outside the Growth Lens folder.

   ```bash
   .venv/bin/python -m growthlens.company new ~/growth-lens-data/acme --name "Acme Foods"
   ```

2. Fill in `raw/product_master.csv` in that folder: one row per product, yours **and** the competitors'. `is_ours` decides which brands are "us" on every page.
3. Put your own margins, promotion fee and funding share in `company.json`. The numbers it starts with are the demo's guesses, and every profit figure depends on them.
4. Start the app on that folder.

   ```bash
   make real DATA=~/growth-lens-data/acme
   ```

5. Open **Sources and mapping** and load the market data first. Then load any other files you have.

The demo is still there with `make dev`. Stop one before starting the other. Other commands take the folder the same way, for example `make weekly DATA=~/growth-lens-data/acme`. Reports, buyer decks and exports are saved inside the company's folder.

## What you need, and what you can leave out

Only the product list and the market data are required. Without the others the app still runs:

| Left out | What you lose |
|---|---|
| Store sales (POS) | Availability and Stores |
| Shipments | The cross-check of sales against shipments |
| Household panel | The panel charts |
| Brand switching | Where a cut item's shoppers go. The assortment review then shows the most a cut could cost |
| Promotion flag column in the market data | Promotions, trade spend, the planner and price sensitivity |
| Distribution (%ACV) column | Distribution gaps and the assortment review |
| Regular price column | Nothing, but it is estimated from the item's weeks without a promotion |

A page that needs something missing says so. Reports and buyer decks leave the section out instead of saying "none".

## company.json

Only `name` is required.

```json
{
  "name": "Acme Foods",
  "premium_brand": "Acme Gold",
  "sibling_groups": {"buns": ["Hamburger Buns", "Hot Dog Buns"]},
  "assumptions": {"gross_margin_pct": 0.42, "retailer_margin_pct": 0.28}
}
```

- `premium_brand` turns on the Premium page. Leave it out if you don't have one.
- `sibling_groups` lists segments where your own items take sales from each other.
- `assumptions` can hold any setting listed under `ASSUMPTIONS` in [config.py](../growthlens/config.py).

Restart the app after changing it.

## Check a file first

```bash
GL_DATA_DIR=~/growth-lens-data/acme .venv/bin/python -m growthlens.filecheck ~/Documents/your-file.csv
```

It says how the columns were read, how many rows the app could use, and why the rest would be left out. It changes nothing, and it prints names and codes from the file but never sales figures. The **Sources and mapping** page shows the same check before you load. A file with no usable rows isn't loaded. Nor is one with a date in the future, because the market data's last week decides what "latest 52 weeks" means. Market data that would leave more than 4 weeks empty is loaded only after you confirm the dates.

## What each file needs

CSV or .xlsx, one header row at the top, data on the first sheet, one row per item per week. Column names can differ: you match them once, and the app remembers.

| File | Required columns | Must match |
|---|---|---|
| Retailer sales by store | retailer, store, product code (UPC), week, units. Also send province and dollars | Retailer is in the market data. Province is a two-letter code |
| Market data | market, UPC, week, dollars, units. Price, promo flag and distribution (ACV) feed the promotion, pricing and distribution pages | Market is written `Retailer - Region`, with a region of Ontario, Quebec, West or Atlantic |
| Shipments | customer, item code (SKU), week, cases | Customer is written `RETAILER DC ON`. SKU is in the product list |
| Household panel | brand, region, period, penetration, buy rate | Brand names match the product list |
| Brand switching | from brand, to brand, share | Same |

For the first three:

- **Weeks** are week-ending dates on the same weekday as the market data (Saturday in the demo), written `2026-12-12` or `12/12/2026`. `12/12/2026` is read as month first.
- **UPCs** have 11 or 12 digits. Format the column as text in Excel, or long codes get rounded.
- **History:** two years of market data, because pages compare the latest 52 weeks with the 52 before.

Two lists sit behind everything, in the company folder's `raw/`:

- `product_master.csv`: upc, sku, description, brand, manufacturer, segment, category, units_per_case, is_private_label, is_ours, base_price. The app needs upc, description, brand, segment, is_private_label and is_ours. Shipments also need sku and units_per_case, and the price-increase check needs base_price
- `store_master.csv`: banner, region, store, acv_weight (the store's share of the retailer's sales in that region). Only store sales use it

## While a load runs

The page shows each step. You can leave it: the load carries on, and every page shows the current numbers until the new ones are ready. One load runs at a time. If a load stops halfway, nothing changes and the page says so. Details are in `runs/last_load.log` in the company's folder.

## If a load looks wrong

New numbers are compared with the live ones first. If they look wrong, the old ones stay and the app says why. When the new ones are right, for example because the vendor restated its history, give a reason and publish them.

To undo a load, open **Data health**, find **Versions**, and choose **Go back to this**. The last five are kept. Files loaded since then move to `held/` in the company's folder, so the next rebuild doesn't bring them back.

## Back it up

```bash
GL_BACKUP_DIR=/Volumes/Backup/acme GL_BACKUP_PASSWORD='a long password' make backup DATA=~/growth-lens-data/acme
```

It saves the files, mappings, tags, activity log and reports, then restores them into a temporary folder and rebuilds, to prove the backup works. Use another disk. With a password the backup is encrypted and includes the accounts. Keep the password somewhere else, because nobody can open the backup without it. The last 14 are kept.

To restore, use a new, empty folder:

```bash
GL_BACKUP_PASSWORD='a long password' .venv/bin/python -m growthlens.backup restore BACKUP_FILE ~/growth-lens-data/acme-restored
make real DATA=~/growth-lens-data/acme-restored
```

`ops/crontab.example` runs this every night, and checks each morning that the backup and the Monday report exist.

## Keep it private

- This GitHub repository is public. Git ignores CSV, Excel, Parquet and DuckDB files wherever they are saved, and everything in `data/` except `data/reference/`.
- That doesn't cover a renamed file, a screenshot, or a number typed into code or a document. Look at `git status` before each commit.
- The setup command refuses to make a company folder inside this one.
- Real item-code aliases go in `sku_aliases.csv` in the company's folder, not in `config/`, which is published. Your own alert rules can go beside it as `alert_rules.json`.
- The browser tests save screenshots into `docs/`, so they refuse to run on anything but the demo data.
- By default no sales figures leave your computer. If you set `ANTHROPIC_API_KEY`, `GL_NLQ_MODE=llm` sends Assistant questions to Claude, and `GL_REPORT_LLM=on` sends report content. Claude also sees whatever it reads through the MCP server, which reads the demo unless you set `GL_DATA_DIR` for it.
- Check that your agreement with the retailer or data provider allows this use.

## What to know first

- **Not yet tried on a real export.** It is tested by loading the demo's numbers under invented names, through the same steps you would use. A real file may still bring surprises.
- **Regions.** The holiday calendar and weather cover Ontario, Quebec, West and Atlantic. Rows for any other region are left out, and the check says how many.
- **Changing a product list.** Edit the CSV, then press **Re-run pipeline and checks** on Data health.
- **Tuning.** The promotion baseline starts from default settings. `make tune DATA=...` chooses better ones from your data and saves them in the company's folder.

## Any other sales or price file: Your datasets

The steps above build the full app around one company. For everything else there is **Your datasets**, which takes one
file at a time and needs no product list. Each dataset stands alone, in `data/datasets/`, and never changes the other pages.

1. Open **Your datasets** and choose a CSV, Excel or Parquet file, up to 25 MB.
2. Check what each column seems to be. The doubtful ones are marked.
3. Load it.

For a larger file, or several with the same columns:

```bash
make dataset FILE="sales-2024.csv sales-2025.csv" NAME="My sales"
```

`SET="price=VALUE"` corrects a guessed column, and `OPTION="start=2011-01-29"` gives the first date when the columns only count days.

**Forecast:** with sales or units by day, week or month, the page also shows the next 13 weeks (or 3 months). It needs 86 weeks
(or 22 months) of history, and says how far off it would have been on your own past. **Break down by** compares the products, stores or regions side by side. It doesn't know about planned promotions.

**Adding newer data:** open the dataset, go to **Add newer data** and choose a file with the same columns, such as next week's export.
It is read the same way as the first one. If some of its days are already there for the same shops, choose whether it replaces those
rows or is added to them. The result is the same as loading every file together. **Undo the last file** takes it out again. From the terminal:

```bash
make dataset-more FILE="week-32.csv" TO="My sales" OVERLAP=replace
make dataset-undo TO="My sales"
```

A dataset loaded before this was added has to be loaded once more first.

**What a file needs:** one column of numbers, either units sold, sales value or a price. Dates, products, brands, categories,
stores and regions are used when they are there. Dates can be daily, weekly, monthly or yearly, in rows or as column headings.

**What it shows**, when the columns allow it: totals and change on a year before, the trend, any breakdown, what moved sales
(price, volume, new and dropped products), promotions, where products are sold, days of the week, and unusual weeks. It lists
what it can't show, with the reason, and how many rows it left out and why.

**Brand prices** appears in the menu once a loaded file has prices, products, brands, shops and pack sizes ("675 g", in a column of its own or
in the product's name). Choose which brands are yours, and it compares them with other brands: price per 100 g, how often each is on sale,
price changes on a year ago, and the same product in different shops. Brands are only compared in the same shop and the same kind of product:
the file's own category, or else the kind of bread read from the product's name. It uses middle prices, with sale prices included.

**Download report (PDF)** on **Your datasets** makes a short summary of the file: totals, what changed, what moved sales, the biggest gains and
falls, and the forecast. It is made on your computer when you press it, and Growth Lens keeps no copy.

**Assistant** can answer questions about a loaded file: choose the file at the top of the page, then ask "top 5 products last 13 weeks" or
"which store is losing sales". Changes are measured over the same weeks as on **Your datasets**, so the two agree. Words it couldn't use are
listed with the answer, and a question it can't answer gets a few it can. These questions are always answered on your computer, also with `GL_NLQ_MODE=llm`. It can't forecast, count or answer
questions about promotions there.

**What it doesn't do:** the promotion planner and the buyer deck still need the full setup above. A
price change is measured on the same products in the same places; an average price is not. The backup (`make backup`) includes
the datasets with your column corrections and brand choices, but not the original files, so keep those too.

It was tested on six public datasets: Iowa liquor sales, Project Hammer grocery prices, Statistics Canada food prices, UCI
Online Retail II, FreshRetailNet-50K and M5. None of them is in this repository.
