-- 0 DP allocations (joins) of the last 4 weeks, ZeroDP_Weekly-style columns + join / calling columns. Reporting DB (postgres).
-- Join on 0 DP = New Join / Rejoin / Resurrection where deposit at allocation <= 0
--   (deposit at allocation = greatest(balance at end of allocation day, sd_amount on the allocation); excl. OWNNOW_TO_OWNNOW / SD_TO_OWNNOW).
-- key = week serial (Sheets date number) || partner, same as ZeroDP_Weekly.
-- attempts / connects = collections_calling_data_raw from join day to the join week's Sunday.
with j as materialized (
  select s.employee_id as etm, s.allocation_date::date as allocation_date, s.category, s.product_type, s.city,
         coalesce(s.sd_amount, 0) as sd_amount
  from analytics.ssot_alloc_dealloc_full s
  where s.category in ('New Join', 'Rejoin', 'Resurrection')
    and s.allocation_date >= date_trunc('week', current_date)::date - 21
    and s.allocation_date <= current_date
),
b as materialized (
  select j.etm, j.allocation_date, j.category, j.product_type, j.city, j.sd_amount, coalesce(sum(d.amount), 0) as bal
  from j
  left join mv_deposits_raw d on d.employee_id = j.etm and d.date <= j.allocation_date
       and d.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW']::text[])
  group by j.etm, j.allocation_date, j.category, j.product_type, j.city, j.sd_amount
),
z as materialized (
  select b.*, greatest(b.bal, b.sd_amount) as dep_at_alloc,
         date_trunc('week', b.allocation_date)::date as wk
  from b
  where greatest(b.bal, b.sd_amount) <= 0
),
c as (
  select z.etm, z.allocation_date,
         coalesce(sum(cd.attempt_count), 0) as attempts,
         coalesce(sum(cd.connect_count), 0) as connects
  from z
  left join collections_calling_data_raw cd
         on cd.partner_et_id = z.etm and cd.date >= z.allocation_date and cd.date <= z.wk + 6
  group by z.etm, z.allocation_date
)
select z.wk                                         as week,
       z.etm                                        as partner_et_id,
       z.city,
       round(z.dep_at_alloc)                        as deposit_at_allocation,
       (z.wk - date '1899-12-30')::text || z.etm    as key,
       z.category                                   as join_category,
       z.product_type                               as product_at_join,
       z.allocation_date                            as join_date,
       z.wk + 6                                     as check_till,
       c.attempts,
       c.connects,
       case when c.connects > 0 then 'Yes' else 'No' end as connected
from z
join c on c.etm = z.etm and c.allocation_date = z.allocation_date
order by week, z.city, partner_et_id
