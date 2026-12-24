-- Our items in one store against the other stores of its retailer-region, latest 52 weeks.
-- carried = sold in the latest 13 weeks. region_carry_pct = share of the region's stores with data
-- that sold it in the latest 13 weeks. est_weekly_if_listed = what a carrying store of the same
-- size sells a week (the region's carrying stores, scaled by acv_weight): the size of a listing gap.
WITH latest AS (SELECT max(week_ending) AS w FROM fact_pos),
me AS (SELECT banner, region, store, acv_weight FROM dim_store WHERE store = $store),
peers AS (SELECT s.store, s.acv_weight FROM dim_store s JOIN me USING (banner, region)
          WHERE s.store IN (SELECT DISTINCT store FROM fact_pos)),
recent AS (
  SELECT f.store, f.upc, sum(f.dollars) AS d13, count(DISTINCT f.week_ending) AS w13
  FROM fact_pos f, latest l
  WHERE f.week_ending > l.w - INTERVAL 91 DAY AND f.store IN (SELECT store FROM peers)
  GROUP BY ALL
),
region_item AS (
  SELECT r.upc, count(*) AS carrying,
         sum(r.d13 / 13) / sum(p.acv_weight) AS weekly_per_acv
  FROM recent r JOIN peers p USING (store) GROUP BY 1
),
mine AS (
  SELECT f.upc,
         sum(f.dollars) FILTER (WHERE f.week_ending > l.w - INTERVAL 364 DAY) AS dollars_l52,
         sum(f.dollars) FILTER (WHERE f.week_ending <= l.w - INTERVAL 364 DAY
                                  AND f.week_ending > l.w - INTERVAL 728 DAY) AS dollars_p52,
         max(f.week_ending) AS last_sold
  FROM fact_pos f, latest l WHERE f.store = $store GROUP BY 1
)
SELECT p.upc, p.description, p.brand, p.segment,
       coalesce(m.dollars_l52, 0) AS dollars_l52, m.dollars_p52, m.last_sold,
       coalesce(r.w13, 0) > 0 AS carried,
       ri.carrying / (SELECT count(*) FROM peers) AS region_carry_pct,
       ri.weekly_per_acv * (SELECT acv_weight FROM me) AS est_weekly_if_listed
FROM dim_product p
LEFT JOIN mine m USING (upc)
LEFT JOIN recent r ON r.upc = p.upc AND r.store = $store
LEFT JOIN region_item ri ON ri.upc = p.upc
WHERE p.is_ours
ORDER BY carried, region_carry_pct DESC NULLS LAST, dollars_l52 DESC;
