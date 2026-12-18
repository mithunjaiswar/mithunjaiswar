-- Zero DP joins (last 4 weeks) + was any call connected from join day to that week's Sunday. Run on reporting_db.
-- Calls: collections_calling_data_raw (attempt_count, connect_count) by partner_et_id + date.
with j as materialized (
  select s.employee_id as etm, s.allocation_date, s.category, s.product_type, coalesce(s.sd_amount, 0) as sd_amount
  from analytics.ssot_alloc_dealloc_full s
  where s.category in ('New Join', 'Rejoin', 'Resurrection')
    and s.allocation_date >= date_trunc('week', current_date)::date - 21
    and s.allocation_date <= current_date
),
b as materialized (
  select j.etm, j.allocation_date, j.category, j.product_type, j.sd_amount, coalesce(sum(d.amount), 0) as bal
  from j
  left join mv_deposits_raw d on d.employee_id = j.etm and d.date <= j.allocation_date
       and d.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW']::text[])
  group by j.etm, j.allocation_date, j.category, j.product_type, j.sd_amount
),
z as materialized (
  select etm, allocation_date, category, product_type, greatest(bal, sd_amount) as dep_at_alloc,
         (date_trunc('week', allocation_date)::date + 6) as week_sunday
  from b
  where greatest(bal, sd_amount) <= 0
),
c as (
  select z.etm, z.allocation_date,
         coalesce(sum(cd.attempt_count), 0) as attempts,
         coalesce(sum(cd.connect_count), 0) as connects
  from z
  left join collections_calling_data_raw cd
         on cd.partner_et_id = z.etm and cd.date >= z.allocation_date and cd.date <= z.week_sunday
  group by z.etm, z.allocation_date
)
select date_trunc('week', z.allocation_date)::date as week,
       z.etm as employee_id,
       z.category as join_category,
       z.product_type as product_at_join,
       z.dep_at_alloc as deposit_at_allocation,
       z.allocation_date::date as join_date,
       z.week_sunday as check_till,
       c.attempts,
       c.connects,
       case when c.connects > 0 then 'Yes' else 'No' end as connected
from z
join c on c.etm = z.etm and c.allocation_date = z.allocation_date
order by week, employee_id
