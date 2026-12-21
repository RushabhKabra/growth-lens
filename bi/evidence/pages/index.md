---
title: This week at a glance
---

<Alert status=warning>
<b>Synthetic demo data</b> for a fictional bakery (Maple Hearth Bakeries). NielsenIQ-style and Numerator-style files, not real data. Built from Growth Lens with make bi; the numbers match the app.
</Alert>

```sql kpi
select * from growthlens.kpi
```

Latest 52 weeks to week ending <Value data={kpi} column=latest_week fmt="mmm d, yyyy"/>, like-for-like against the prior 52.

<BigValue data={kpi} value=our_sales_l52 title="Our sales, L52" fmt=usd1m/>
<BigValue data={kpi} value=our_yoy title="Our sales vs last year" fmt=pct1/>
<BigValue data={kpi} value=cat_yoy title="Category vs last year" fmt=pct1/>
<BigValue data={kpi} value=our_share title="Our dollar share" fmt=pct1/>
<BigValue data={kpi} value=our_share_chg_pts title="Share change (pts)" fmt=num1/>
<BigValue data={kpi} value=pl_share_chg_pts title="Private label share change (pts)" fmt=num1/>

## Our sales and the category, week by week

```sql weekly
select week_ending,
       sum(dollars) filter (where is_ours) as our_sales,
       sum(dollars) filter (where is_private_label) as private_label,
       sum(dollars) as category
from growthlens.sales_weekly
group by 1 order by 1
```

<LineChart data={weekly} x=week_ending y={['our_sales', 'private_label']} yFmt=usd0k title="Weekly sales, $" />

## Promotions in one line

```sql promo_line
select promo_events, trade_spend, promo_net, promo_net_low, promo_net_high, events_could_pay_back, retailer_gain, promo_net + retailer_gain as joint, median_lift, median_net_lift,
       plan_events, plan_our_margin, plan_retailer_gain
from growthlens.kpi
```

<BigValue data={promo_line} value=promo_events title="Promo events, L52" fmt=num0/>
<BigValue data={promo_line} value=promo_net title="Our net after trade spend" fmt=usd0k/>
<BigValue data={promo_line} value=retailer_gain title="The retailer's gain" fmt=usd0k/>
<BigValue data={promo_line} value=joint title="Both sides together" fmt=usd0k/>
<BigValue data={promo_line} value=plan_events title="2027 plan: events where both gain" fmt=num0/>

Median lift <Value data={promo_line} column=median_lift fmt=pct0/>, or <Value data={promo_line} column=median_net_lift fmt=pct0/> net of sales taken from our own other items. Our net has a rough 95% range of <Value data={promo_line} column=promo_net_low fmt=usd0k/> to <Value data={promo_line} column=promo_net_high fmt=usd0k/> from each event's lift noise and a baseline error every series shares (make tune measures it on held-out weeks). <Value data={promo_line} column=events_could_pay_back fmt=num0/> events could pay back at the top of their lift range. See [Promotions](/promotions) and [the 2027 plan](/plan).
