-- Facts, with every cleaning rule visible here. Each fix leaves a flag column
-- so nothing is changed silently. The DQ log explains each flag.

-- 1. Syndicated (NielsenIQ-style). Normalize UPC; when a later file restates a
--    market-UPC-week, the later file wins (load_seq); then one row per key.
CREATE OR REPLACE TABLE fact_market_sales AS
WITH latest AS (
  SELECT * FROM stg_syndicated
  QUALIFY load_seq = max(load_seq) OVER (PARTITION BY market, upc12(upc), week_ending)
)
SELECT week_ending, market, upc12(upc) AS upc,
       sum(dollars) AS dollars, sum(units) AS units,
       sum(dollars) / nullif(sum(units), 0) AS avg_price,
       max(base_price) AS base_price, max(acv) AS acv,
       bool_or(promo_flag = 'Y') AS on_promo
FROM latest
GROUP BY ALL;

-- 2. POS. Rules: (a) UPC check digit restored, (b) one row per key: a later file
--    replaces an earlier one (a resend), and exact duplicates inside one file collapse,
--    (c) quantity outliers (> 20x the store-item median) replaced by that median.
CREATE OR REPLACE TABLE fact_pos AS
WITH typed AS (
  SELECT week_ending, upper(banner) AS banner_u, province_region(province) AS region, store,
         upc12(upc) AS upc, units, dollars, load_seq
  FROM stg_pos
), dedup AS (
  SELECT * EXCLUDE (load_seq) FROM typed
  QUALIFY row_number() OVER (PARTITION BY banner_u, store, upc, week_ending ORDER BY load_seq DESC, units) = 1
), med AS (
  SELECT *, median(units) OVER (PARTITION BY store, upc) AS med_units FROM dedup
)
SELECT week_ending, b.banner, m.region, store, upc,
       CASE WHEN units > 20 * med_units AND med_units > 0 THEN med_units ELSE units END AS units,
       CASE WHEN units > 20 * med_units AND med_units > 0 THEN dollars * med_units / units ELSE dollars END AS dollars,
       (units > 20 * med_units AND med_units > 0) AS outlier_replaced
FROM med m
JOIN (SELECT DISTINCT banner FROM dim_market) b ON upper(b.banner) = m.banner_u;

-- 3. Shipments. Rules: (a) SKU aliases resolved, (b) rows keyed in units instead of
--    cases (value / units_per_case close to the normal level) converted back.
CREATE OR REPLACE TABLE fact_shipments AS
WITH s AS (
  SELECT st.week_ending, st.customer,
         coalesce(a.sku, st.sku) AS sku, st.sku AS sku_as_sent,
         st.cases, st.net_dollars
  FROM stg_shipments st LEFT JOIN sku_aliases a ON a.alias_sku = st.sku
  QUALIFY st.load_seq = max(st.load_seq) OVER (PARTITION BY st.customer, coalesce(a.sku, st.sku), st.week_ending)
), j AS (
  SELECT s.*, p.upc, p.units_per_case,
         median(s.cases) OVER (PARTITION BY s.customer, s.sku) AS med_cases
  FROM s LEFT JOIN dim_product p ON p.sku = s.sku
), fixed AS (
  SELECT *,
    (cases > 6 * med_cases AND abs(cases / units_per_case / nullif(med_cases, 0) - 1) < 0.6) AS units_as_cases_fixed
  FROM j
)
SELECT week_ending, customer,
       m.banner, m.region,
       sku, sku_as_sent, upc,
       CASE WHEN units_as_cases_fixed THEN cases / units_per_case ELSE cases END AS cases,
       (CASE WHEN units_as_cases_fixed THEN cases / units_per_case ELSE cases END) * units_per_case AS units,
       net_dollars, units_as_cases_fixed
FROM fixed
LEFT JOIN dim_market m
  ON upper(m.banner) = trim(regexp_extract(customer, '^(.*) DC ', 1))
 AND m.region = province_region(regexp_extract(customer, ' DC ([A-Z]{2})$', 1));

-- 4. Panel (Numerator-style)
CREATE OR REPLACE TABLE fact_panel AS
SELECT brand, region, period, period_end, penetration_pct, buy_rate, trips_per_buyer,
       spend_per_trip, buyers_000
FROM stg_panel;

CREATE OR REPLACE TABLE fact_switching AS SELECT * FROM stg_switching;
