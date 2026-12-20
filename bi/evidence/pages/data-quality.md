---
title: Data quality
---

<Alert status=warning>
<b>Synthetic demo data</b> for a fictional bakery (Maple Hearth Bakeries). NielsenIQ-style and Numerator-style files, not real data. Built from Growth Lens with make bi; the numbers match the app.
</Alert>

Issues from the latest load, and how POS compares with shipments week by week. Each week is judged against the previous 13 weeks; a feed that has always been off is caught by comparing it with the other feeds.

```sql issues
select severity, check_name, entity, coalesce(strftime(week_ending, '%Y-%m-%d'), 'all weeks') as week, detail, status, owner
from growthlens.data_quality
order by case severity when 'high' then 0 when 'medium' then 1 else 2 end, check_name
```

<DataTable data={issues} rows=all wrapTitles=true>
  <Column id=severity/>
  <Column id=check_name title="Check"/>
  <Column id=entity/>
  <Column id=week/>
  <Column id=detail wrap=true/>
  <Column id=status/>
</DataTable>

## POS against shipments

```sql markets
select distinct market from growthlens.reconciliation order by 1
```

<Dropdown data={markets} name=market value=market defaultValue="Lakeshore Foods - Quebec"/>

```sql recon
select week_ending, pos_to_ship as "POS / shipments", pos_to_ship_norm as "Previous 13 weeks", flagged
from growthlens.reconciliation where market = '${inputs.market.value}' order by 1
```

<LineChart data={recon} x=week_ending y={['POS / shipments', 'Previous 13 weeks']} yFmt=num2 title="Ratio of POS units to shipment units"/>

```sql levels
select market, median(pos_to_ship) as usual_ratio, count(*) filter (where flagged) as flagged_weeks
from growthlens.reconciliation group by 1 order by 2
```

<DataTable data={levels} rows=all>
  <Column id=market/>
  <Column id=usual_ratio title="Usual POS / shipments" fmt=num2/>
  <Column id=flagged_weeks fmt=num0/>
</DataTable>
