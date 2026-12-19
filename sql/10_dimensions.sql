-- Dimensions: product, market (banner x region), week.
CREATE OR REPLACE TABLE dim_product AS
SELECT upc12(upc) AS upc, sku, description, brand, manufacturer, segment, category,
       CAST(units_per_case AS INT) AS units_per_case,
       CAST(is_private_label AS BOOLEAN) AS is_private_label,
       CAST(is_ours AS BOOLEAN) AS is_ours,
       CAST(base_price AS DOUBLE) AS list_price
FROM product_master;

CREATE OR REPLACE TABLE dim_market AS
SELECT DISTINCT market,
       trim(split_part(market, ' - ', 1)) AS banner,
       trim(split_part(market, ' - ', 2)) AS region
FROM stg_syndicated;

CREATE OR REPLACE TABLE dim_store AS
SELECT banner, region, store, CAST(acv_weight AS DOUBLE) AS acv_weight FROM store_master;

-- One row per Saturday week-ending date in the syndicated range (the reference calendar)
CREATE OR REPLACE TABLE dim_week AS
WITH bounds AS (SELECT min(week_ending) lo, max(week_ending) hi FROM stg_syndicated),
cal AS (SELECT CAST(unnest(generate_series(lo, hi, INTERVAL 7 DAY)) AS DATE) AS week_ending FROM bounds)
SELECT week_ending,
       year(week_ending) AS year,
       weekofyear(week_ending) AS week_of_year,
       CAST(floor((row_number() OVER (ORDER BY week_ending) - 1) / 4) + 1 AS INT) AS period_4wk,
       row_number() OVER (ORDER BY week_ending DESC) AS weeks_ago_plus1,
       CASE WHEN row_number() OVER (ORDER BY week_ending DESC) <= 52 THEN 'L52'
            WHEN row_number() OVER (ORDER BY week_ending DESC) <= 104 THEN 'P52' END AS l52_bucket
FROM cal;
