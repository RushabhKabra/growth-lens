---
title: Promotions
---

<Alert status=warning>
<b>Synthetic demo data</b> for a fictional bakery (Maple Hearth Bakeries). NielsenIQ-style and Numerator-style files, not real data. Built from Growth Lens with make bi; the numbers match the app.
</Alert>

Every promotion of our items in the latest 52 weeks, measured against a baseline that allows for season, holidays, weather, price and distribution. Our net counts only extra units not taken from our own other items; the retailer's gain is their margin on what the whole category gained, less their share of the discount. Funding share assumed: 50%.

```sql segments
select distinct segment from growthlens.promo_events order by 1
```

<Dropdown data={segments} name=segment value=segment>
  <DropdownOption value="%" valueLabel="All segments"/>
</Dropdown>

```sql by_segment
select segment, count(*) as events, sum(spend) as trade_spend, sum(incremental_margin) as extra_margin,
       sum(our_net) as our_net, sum(retailer_gain) as retailer_gain, sum(joint_value) as joint_value,
       sum(case when win_win then 1 else 0 end) as both_could_gain, median(lift_pct) as median_lift,
       median(net_lift_pct) as median_net_lift
from growthlens.promo_events
where in_l52 and segment like '${inputs.segment.value}'
group by 1 order by joint_value
```

<BarChart data={by_segment} x=segment y={['our_net', 'retailer_gain']} type=grouped yFmt=usd0k swapXY=true title="Who gained and who lost, by segment"/>

<DataTable data={by_segment} rows=all>
  <Column id=segment/>
  <Column id=events fmt=num0/>
  <Column id=trade_spend fmt=usd0k/>
  <Column id=extra_margin fmt=usd0k/>
  <Column id=our_net fmt=usd0k contentType=delta/>
  <Column id=retailer_gain fmt=usd0k contentType=delta/>
  <Column id=joint_value title="Both sides" fmt=usd0k contentType=delta/>
  <Column id=median_lift fmt=pct0/>
  <Column id=median_net_lift title="Median lift, net of our items" fmt=pct0/>
  <Column id=both_could_gain title="Events with a funding share both accept" fmt=num0/>
</DataTable>

## Lift against discount

```sql events
select * from growthlens.promo_events where in_l52 and segment like '${inputs.segment.value}'
```

<ScatterPlot data={events} x=discount_pct y=lift_pct series=segment xFmt=pct0 yFmt=pct0 title="Each dot is one promotion"/>

## Where the extra units came from

```sql rates
select * from growthlens.switch_rates order by type, applies_to
```

<DataTable data={rates} rows=all>
  <Column id=type/>
  <Column id=applies_to title="Group or segment"/>
  <Column id=rate title="Share of a promo's extra units" fmt=pct1/>
  <Column id=low95 title="95% low" fmt=pct1/>
  <Column id=high95 title="95% high" fmt=pct1/>
  <Column id=events fmt=num0/>
</DataTable>
