-- 0 DP allocations (joins) of the last 4 weeks, ZeroDP_Weekly-style columns + join / calling columns. Reporting DB (postgres).
-- Join on 0 DP = New Join / Rejoin / Resurrection where deposit at allocation <= 0
--   (deposit at allocation = greatest(balance at end of allocation day, sd_amount on the allocation); excl. OWNNOW_TO_OWNNOW / SD_TO_OWNNOW).
-- key = week serial (Sheets date number) || partner, same as ZeroDP_Weekly.
-- attempts / connects = collections_calling_data_raw from join day to the join week's Sunday.
-- dto_ownnow_* = first allocation in DTO / Own Now after this join (any later allocation of the same partner), till today.
-- agent = agent_username from mv_collections_calling_masterlist (latest snapshot) for the join week; if blank there, the next week that has one.
with j as materialized (
  select s.employee_id as etm, s.allocation_date as alloc_ts, s.allocation_date::date as allocation_date,
         s.category, s.product_type, s.city, coalesce(s.sd_amount, 0) as sd_amount
  from analytics.ssot_alloc_dealloc_full s
  where s.category in ('New Join', 'Rejoin', 'Resurrection')
    and s.allocation_date >= date_trunc('week', current_date)::date - 21
    and s.allocation_date <= current_date
),
b as materialized (
  select j.etm, j.alloc_ts, j.allocation_date, j.category, j.product_type, j.city, j.sd_amount,
         coalesce(sum(d.amount), 0) as bal
  from j
  left join mv_deposits_raw d on d.employee_id = j.etm and d.date <= j.allocation_date
       and d.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW']::text[])
  group by j.etm, j.alloc_ts, j.allocation_date, j.category, j.product_type, j.city, j.sd_amount
),
z as materialized (
  select b.*, greatest(b.bal, b.sd_amount) as dep_at_alloc,
         date_trunc('week', b.allocation_date)::date as wk
  from b
  where greatest(b.bal, b.sd_amount) <= 0
),
c as (
  select z.etm, z.alloc_ts,
         coalesce(sum(cd.attempt_count), 0) as attempts,
         coalesce(sum(cd.connect_count), 0) as connects
  from z
  left join collections_calling_data_raw cd
         on cd.partner_et_id = z.etm and cd.date >= z.allocation_date and cd.date <= z.wk + 6
  group by z.etm, z.alloc_ts
),
u as (
  select distinct on (z.etm, z.alloc_ts) z.etm, z.alloc_ts,
         s.allocation_date::date as up_date, s.product_type as up_product
  from z
  join analytics.ssot_alloc_dealloc_full s
    on s.employee_id = z.etm and s.allocation_date > z.alloc_ts
   and s.product_type in ('DTO', 'Own Now')
  order by z.etm, z.alloc_ts, s.allocation_date
),
ml as materialized (
  select distinct on (m.week, m.partner_et_id) m.week, m.partner_et_id, trim(m.agent_username) as agent
  from mv_collections_calling_masterlist m
  where m.week >= date_trunc('week', current_date)::date - 21
    and m.partner_et_id in (select etm from z)
    and coalesce(trim(m.agent_username), '') not in ('', '-', 'NA', 'NaN', '#N/A', 'Agent_Missing', 'Agent Missing', 'Unassigned', '#REF!')
  order by m.week, m.partner_et_id, m.snapshot_date desc
),
ag as (
  select distinct on (z.etm, z.alloc_ts) z.etm, z.alloc_ts, ml.agent, ml.week as agent_week
  from z
  join ml on ml.partner_et_id = z.etm and ml.week >= z.wk
  order by z.etm, z.alloc_ts, ml.week
)
select z.wk                                         as week,
       z.etm                                        as partner_et_id,
       z.city,
       round(z.dep_at_alloc)                        as deposit_at_allocation,
       (z.wk - date '1899-12-30')::text || '+' || z.etm as key,
       z.category                                   as join_category,
       z.product_type                               as product_at_join,
       z.allocation_date                            as join_date,
       z.wk + 6                                     as check_till,
       c.attempts,
       c.connects,
       case when c.connects > 0 then 'Yes' else 'No' end as connected,
       case when u.up_date is not null then 'Yes' else 'No' end as moved_to_dto_ownnow,
       u.up_date                                    as dto_ownnow_alloc_date,
       u.up_product                                 as dto_ownnow_product,
       u.up_date - z.allocation_date                as days_after_join,
       coalesce(ag.agent, 'Agent_Missing')          as agent,
       ag.agent_week
from z
join c on c.etm = z.etm and c.alloc_ts = z.alloc_ts
left join u on u.etm = z.etm and u.alloc_ts = z.alloc_ts
left join ag on ag.etm = z.etm and ag.alloc_ts = z.alloc_ts
order by week, z.city, partner_et_id
