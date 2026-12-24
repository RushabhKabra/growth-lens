-- Per retailer (banner), with our premium brand ($premium; '' when there is none): our sales and dollar share, latest 52 weeks vs prior 52, like-for-like.
WITH b AS (
  SELECT banner,
         sum(dollars) FILTER (WHERE is_ours AND l52_bucket = 'L52') AS our_l52,
         sum(dollars) FILTER (WHERE is_ours AND l52_bucket = 'P52') AS our_p52,
         sum(dollars) FILTER (WHERE l52_bucket = 'L52') AS cat_l52,
         sum(dollars) FILTER (WHERE l52_bucket = 'P52') AS cat_p52,
         sum(dollars) FILTER (WHERE is_private_label AND l52_bucket = 'L52') AS pl_l52,
         sum(dollars) FILTER (WHERE is_private_label AND l52_bucket = 'P52') AS pl_p52,
         sum(dollars) FILTER (WHERE brand = $premium AND l52_bucket = 'L52') AS premium_l52,
         sum(dollars) FILTER (WHERE brand = $premium AND l52_bucket = 'P52') AS premium_p52
  FROM v_sales_lfl GROUP BY 1
)
SELECT banner, our_l52, our_l52 / our_p52 - 1 AS our_yoy,
       our_l52 / cat_l52 AS our_share, (our_l52 / cat_l52 - our_p52 / cat_p52) * 100 AS our_share_chg_pts,
       (pl_l52 / cat_l52 - pl_p52 / cat_p52) * 100 AS pl_share_chg_pts,
       premium_l52 / premium_p52 - 1 AS premium_yoy
FROM b ORDER BY our_l52 DESC;
