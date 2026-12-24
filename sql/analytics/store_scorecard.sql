-- One row per store in the store master, for one retailer and region (or all), from store POS.
-- Our sales only: the retailer's POS feed carries our items, not the whole category.
--
-- YoY is like-for-like: a week counts only if the store sent data in both that week and the
--   same week a year earlier, so feed gaps don't show up as sales changes.
-- Index = the store's share of our weekly sales in its retailer-region / its share of the
--   retailer's volume there (acv_weight, from the store master) x 100, among stores with data.
--   100 = sells what its size predicts.
WITH latest AS (SELECT max(week_ending) AS w FROM fact_pos),
active AS (SELECT DISTINCT store, week_ending FROM fact_pos),
wk AS (
  SELECT f.*, CASE WHEN f.week_ending > l.w - INTERVAL 364 DAY THEN 'L52'
                   WHEN f.week_ending > l.w - INTERVAL 728 DAY THEN 'P52' END AS bucket,
         f.week_ending > l.w - INTERVAL 91 DAY AS l13
  FROM fact_pos f, latest l
),
lfl AS (
  SELECT wk.store, wk.bucket, wk.dollars FROM wk
  JOIN active a ON a.store = wk.store
   AND a.week_ending = CASE WHEN wk.bucket = 'L52' THEN wk.week_ending - INTERVAL 364 DAY
                            ELSE wk.week_ending + INTERVAL 364 DAY END
  WHERE wk.bucket IS NOT NULL
),
yoy AS (
  SELECT store, sum(dollars) FILTER (WHERE bucket = 'L52') / nullif(sum(dollars) FILTER (WHERE bucket = 'P52'), 0) - 1 AS yoy_pct
  FROM lfl GROUP BY 1
),
tot AS (
  SELECT store,
         sum(dollars) FILTER (WHERE bucket = 'L52') AS dollars_l52,
         count(DISTINCT week_ending) FILTER (WHERE bucket = 'L52') AS weeks_l52,
         count(DISTINCT upc) FILTER (WHERE l13) AS items_l13,
         max(week_ending) AS last_week
  FROM wk GROUP BY 1
),
base AS (
  SELECT s.banner, s.region, s.store, s.acv_weight, t.dollars_l52, t.weeks_l52, t.items_l13, t.last_week, y.yoy_pct,
         t.dollars_l52 / nullif(t.weeks_l52, 0) AS weekly_dollars
  FROM dim_store s LEFT JOIN tot t USING (store) LEFT JOIN yoy y USING (store)
  WHERE ($banner = 'All' OR s.banner = $banner) AND ($region = 'All' OR s.region = $region)
)
SELECT *,
       100 * (weekly_dollars / sum(weekly_dollars) OVER m)
           / (acv_weight / sum(acv_weight) FILTER (WHERE weekly_dollars IS NOT NULL) OVER m) AS size_index,
       CASE WHEN weekly_dollars IS NOT NULL THEN rank() OVER (PARTITION BY banner, region ORDER BY
           weekly_dollars / acv_weight DESC NULLS LAST) END AS rank_in_region,
       count(*) FILTER (WHERE weekly_dollars IS NOT NULL) OVER m AS stores_with_data
FROM base
WINDOW m AS (PARTITION BY banner, region)
ORDER BY banner, region, size_index DESC NULLS LAST;
