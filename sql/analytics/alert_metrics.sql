-- KPI alert inputs (growthlens/alerts.py): our and category dollars and units for the latest
-- $weeks weeks and the same weeks a year earlier, by one dimension ($by = banner, segment,
-- region or total). Uses v_sales_lfl, so a market-week counts only if it has data in both years.
WITH wk AS (SELECT max(week_ending) AS latest FROM v_sales_lfl),
s AS (
  SELECT CASE $by WHEN 'banner' THEN banner WHEN 'segment' THEN segment
                  WHEN 'region' THEN region ELSE 'All' END AS scope,
         CASE WHEN week_ending > wk.latest - to_days(CAST(7 * $weeks AS INTEGER)) THEN 'cur'
              WHEN week_ending <= wk.latest - INTERVAL 364 DAY
               AND week_ending > wk.latest - INTERVAL 364 DAY - to_days(CAST(7 * $weeks AS INTEGER)) THEN 'ya'
         END AS per,
         is_ours, dollars, units
  FROM v_sales_lfl, wk
)
SELECT scope,
       (SELECT latest FROM wk) AS latest_week,
       sum(dollars) FILTER (WHERE is_ours AND per = 'cur') AS our_dollars,
       sum(dollars) FILTER (WHERE is_ours AND per = 'ya')  AS our_dollars_ya,
       sum(units)   FILTER (WHERE is_ours AND per = 'cur') AS our_units,
       sum(units)   FILTER (WHERE is_ours AND per = 'ya')  AS our_units_ya,
       sum(dollars) FILTER (WHERE per = 'cur') AS cat_dollars,
       sum(dollars) FILTER (WHERE per = 'ya')  AS cat_dollars_ya,
       sum(units)   FILTER (WHERE per = 'cur') AS cat_units,
       sum(units)   FILTER (WHERE per = 'ya')  AS cat_units_ya
FROM s WHERE per IS NOT NULL
GROUP BY scope ORDER BY scope;
