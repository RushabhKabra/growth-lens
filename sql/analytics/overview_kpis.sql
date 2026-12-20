-- Uses v_sales_lfl: only market-weeks with data in both the latest and prior 52 weeks.
-- Headline KPIs: our $ and share, latest 52 weeks vs prior 52, plus latest week vs a year ago.
WITH b AS (
  SELECT l52_bucket,
         sum(dollars) FILTER (WHERE is_ours) AS our_dollars,
         sum(units)   FILTER (WHERE is_ours) AS our_units,
         sum(dollars) AS cat_dollars,
         sum(dollars) FILTER (WHERE is_private_label) AS pl_dollars
  FROM v_sales_lfl GROUP BY 1
), wk AS (
  SELECT max(week_ending) AS latest FROM v_sales_lfl
), lw AS (
  SELECT sum(dollars) FILTER (WHERE is_ours AND week_ending = (SELECT latest FROM wk)) AS our_latest,
         sum(dollars) FILTER (WHERE is_ours AND week_ending = (SELECT latest FROM wk) - INTERVAL 364 DAY) AS our_latest_ya
  FROM v_sales_lfl
)
SELECT (SELECT latest FROM wk) AS latest_week,
       l.our_dollars AS our_dollars_l52, p.our_dollars AS our_dollars_p52,
       l.our_units AS our_units_l52, p.our_units AS our_units_p52,
       l.cat_dollars AS cat_dollars_l52, p.cat_dollars AS cat_dollars_p52,
       l.our_dollars / l.cat_dollars AS our_share_l52, p.our_dollars / p.cat_dollars AS our_share_p52,
       l.pl_dollars / l.cat_dollars AS pl_share_l52, p.pl_dollars / p.cat_dollars AS pl_share_p52,
       lw.our_latest, lw.our_latest_ya
FROM b l, b p, lw WHERE l.l52_bucket = 'L52' AND p.l52_bucket = 'P52';
