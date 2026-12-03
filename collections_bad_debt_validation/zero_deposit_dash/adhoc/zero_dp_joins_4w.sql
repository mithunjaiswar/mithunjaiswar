-- Zero DP joins, last 4 weeks (Monday 3 weeks back -> today). Run on reporting_db.
-- raw_v2 logic: join = New Join / Rejoin / Resurrection; deposit at allocation =
-- greatest(deposit balance at end of allocation day, sd_amount on the allocation). Excludes OWNNOW_TO_OWNNOW / SD_TO_OWNNOW.
with j as materialized (
  select s.employee_id as etm, s.allocation_date, s.category, coalesce(s.sd_amount, 0) as sd_amount
  from analytics.ssot_alloc_dealloc_full s
  where s.category in ('New Join', 'Rejoin', 'Resurrection')
    and s.allocation_date >= date_trunc('week', current_date)::date - 21
    and s.allocation_date <= current_date
),
b as (
  select j.etm, j.allocation_date, j.category, j.sd_amount, coalesce(sum(d.amount), 0) as bal
  from j
  left join mv_deposits_raw d on d.employee_id = j.etm and d.date <= j.allocation_date
       and d.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW']::text[])
  group by j.etm, j.allocation_date, j.category, j.sd_amount
)
select date_trunc('week', allocation_date)::date as week,
       etm as employee_id,
       category as join_category,
       greatest(bal, sd_amount) as deposit_at_allocation
from b
where greatest(bal, sd_amount) <= 0
order by week, employee_id
