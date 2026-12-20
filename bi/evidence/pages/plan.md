---
title: The 2027 promotion plan
---

<Alert status=warning>
<b>Synthetic demo data</b> for a fictional bakery (Maple Hearth Bakeries). NielsenIQ-style and Numerator-style files, not real data. Built from Growth Lens with make bi; the numbers match the app.
</Alert>

Only events where both we and the retailer come out ahead: every week, discount (15–35%) and length (1–3 weeks) was tried for each item and market. "We fund" is the middle of the range both sides accept, which splits the gain evenly. Assumes no competitor promotions and normal weather.

```sql plan
select * from growthlens.promo_plan order by start_week, market
```

```sql plan_totals
select count(*) as events, sum(our_margin) as our_margin, sum(retailer_gain) as retailer_gain from growthlens.promo_plan
```

<BigValue data={plan_totals} value=events title="Events where both sides gain" fmt=num0/>
<BigValue data={plan_totals} value=our_margin title="Our margin from the plan" fmt=usd0k/>
<BigValue data={plan_totals} value=retailer_gain title="The retailer's gain" fmt=usd0k/>

```sql plan_by_segment
select segment, count(*) as events, sum(our_margin) as our_margin, sum(retailer_gain) as retailer_gain
from growthlens.promo_plan group by 1 order by 2 desc
```

<BarChart data={plan_by_segment} x=segment y=events title="Planned events by segment"/>

<DataTable data={plan} rows=30 search=true>
  <Column id=start_week title="Starts (week ending)" fmt="yyyy-mm-dd"/>
  <Column id=weeks/>
  <Column id=brand/>
  <Column id=segment/>
  <Column id=market/>
  <Column id=holiday/>
  <Column id=discount_pct title="Discount" fmt=pct0/>
  <Column id=funding_share title="We fund" fmt=pct0/>
  <Column id=funding_min title="From" fmt=pct0/>
  <Column id=funding_max title="To" fmt=pct0/>
  <Column id=net_incremental_units title="Extra units, net" fmt=num0/>
  <Column id=our_margin fmt=usd0/>
  <Column id=retailer_gain fmt=usd0/>
</DataTable>
