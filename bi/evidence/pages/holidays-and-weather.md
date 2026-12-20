---
title: Holidays and weather
---

<Alert status=warning>
<b>Synthetic demo data</b> for a fictional bakery (Maple Hearth Bakeries). NielsenIQ-style and Numerator-style files, not real data. Built from Growth Lens (`make bi`); the numbers match the app.
</Alert>

```sql regions
select distinct region from growthlens.holidays order by 1
```

```sql years
select distinct year from growthlens.holidays where year >= 2025 order by 1
```

<Dropdown data={regions} name=region value=region defaultValue="Ontario"/>
<Dropdown data={years} name=year value=year defaultValue=2027/>

## Holidays to plan for

```sql hol
select holiday_date, holiday, holiday_group, kind, shopping_week_ending
from growthlens.holidays
where region = '${inputs.region.value}' and year = ${inputs.year.value}
order by holiday_date
```

<DataTable data={hol} rows=all>
  <Column id=holiday_date fmt="ddd mmm d"/>
  <Column id=holiday/>
  <Column id=holiday_group title="Group"/>
  <Column id=kind/>
  <Column id=shopping_week_ending title="Shopping week ending" fmt="yyyy-mm-dd"/>
</DataTable>

Statutory holidays come from the `holidays` package for each province standing in for the region; retail events are computed. Each holiday sits in the week people shop for it.

## Weather against normal

```sql wx
select week_ending, temp_c as "Mean °C", temp_normal_c as "Normal °C", source
from growthlens.weather where region = '${inputs.region.value}' order by 1
```

<LineChart data={wx} x=week_ending y={['Mean °C', 'Normal °C']} yFmt=num1 title="Weekly mean temperature"/>

Source: <Value data={wx} column=source/>
