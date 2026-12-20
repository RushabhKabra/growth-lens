-- Analysis-ready view: syndicated sales with every dimension attached.
CREATE OR REPLACE VIEW v_sales AS
SELECT f.week_ending, w.year, w.week_of_year, w.period_4wk, w.l52_bucket,
       f.market, m.banner, m.region,
       f.upc, p.description, p.brand, p.manufacturer, p.segment, p.category,
       p.is_ours, p.is_private_label,
       f.dollars, f.units, f.avg_price, f.base_price, f.acv, f.on_promo
FROM fact_market_sales f
JOIN dim_product p USING (upc)
JOIN dim_market m USING (market)
JOIN dim_week w USING (week_ending);

-- Like-for-like view for L52 vs P52 comparisons (Council 2 fix 4): a market-week counts
-- only if the same market also has data 52 weeks away in the other period. A missing week
-- in one year (for example Cedar Market - Atlantic, W/E 2025-08-09) then drops its
-- counterpart in the other year too, instead of showing up as a fake share move.
CREATE OR REPLACE VIEW v_sales_lfl AS
WITH mw AS (SELECT DISTINCT market, week_ending FROM fact_market_sales)
SELECT s.*
FROM v_sales s
WHERE s.l52_bucket IS NOT NULL
  AND EXISTS (
    SELECT 1 FROM mw
    WHERE mw.market = s.market
      AND mw.week_ending = CASE WHEN s.l52_bucket = 'L52' THEN s.week_ending - INTERVAL 364 DAY
                                ELSE s.week_ending + INTERVAL 364 DAY END);

-- What the like-for-like rule dropped, for the warning shown next to L52 vs P52 numbers.
CREATE OR REPLACE VIEW v_lfl_excluded AS
SELECT s.market, s.week_ending, s.l52_bucket, count(*) AS rows_dropped
FROM v_sales s ANTI JOIN v_sales_lfl l USING (market, upc, week_ending)
WHERE s.l52_bucket IS NOT NULL
GROUP BY ALL;

-- One row per region x week: the holidays people shop for that week (shopping week, see
-- growthlens/calendar.py) and the weather against normal. Weather is real Open-Meteo history
-- when `make weather` has run; otherwise a synthetic stand-in, named in the source column.
CREATE OR REPLACE VIEW v_region_week AS
WITH regions AS (SELECT DISTINCT region FROM dim_market),
hol AS (
  SELECT region, week_ending, string_agg(holiday, ', ' ORDER BY holiday_date) AS holidays,
         list(DISTINCT holiday_group) AS holiday_groups, bool_or(summer_long_weekend) AS summer_long_weekend
  FROM dim_holiday GROUP BY ALL
)
SELECT r.region, w.week_ending, h.holidays, h.holiday_groups, coalesce(h.summer_long_weekend, false) AS summer_long_weekend,
       x.temp_c, x.temp_normal_c, x.temp_anomaly_c, x.precip_mm, x.source AS weather_source
FROM regions r CROSS JOIN dim_week w
LEFT JOIN hol h ON h.region = r.region AND h.week_ending = w.week_ending
LEFT JOIN fact_weather x ON x.region = r.region AND x.week_ending = w.week_ending;
