with m as (
  select distinct on (x.week, x.partner_et_id, x.agent)
         x.*
  from (
    select l.snapshot_date, l.city, l.week, l.date, l.partner_et_id,
           nullif(trim(regexp_replace(coalesce(l.agent_username, ''), '^@\s*', '')), '') as agent,
           coalesce(case when l.critical_risk_disposition ilike any (array['interested - dto%', 'interested - own%', 'converted%'])
                         then l.critical_risk_disposition end,
                    case when l.zero_dp_pitch_disposition ilike any (array['interested - dto%', 'interested - own%', 'converted%'])
                         then l.zero_dp_pitch_disposition end) as pitch
    from mv_collections_calling_masterlist l
    where l.snapshot_date >= date_trunc('week', current_date)::date - 77
      and l.week >= date_trunc('week', current_date)::date - 77
  ) x
  where x.pitch is not null
  order by x.week, x.partner_et_id, x.agent, x.date desc nulls last, x.snapshot_date desc
),
u as (
  select distinct on (m.week, m.partner_et_id, m.agent) m.week, m.partner_et_id, m.agent,
         s.allocation_date::date as up_date, s.product_type as up_product
  from m
  join analytics.ssot_alloc_dealloc_full s
    on s.employee_id = m.partner_et_id
   and s.allocation_date::date >= coalesce(m.date, m.week)
   and s.product_type in ('DTO', 'Own Now')
  order by m.week, m.partner_et_id, m.agent, s.allocation_date
),
c as (
  select m.week, m.partner_et_id, m.agent,
         coalesce(sum(cd.attempt_count), 0) as attempts,
         coalesce(sum(cd.connect_count), 0) as connects
  from m
  left join u on u.week = m.week and u.partner_et_id = m.partner_et_id and u.agent is not distinct from m.agent
  left join collections_calling_data_raw cd
         on cd.partner_et_id = m.partner_et_id
        and cd.date >= coalesce(m.date, m.week)
        and cd.date <= coalesce(u.up_date, current_date)
  group by m.week, m.partner_et_id, m.agent
)
select m.snapshot_date,
       m.city                                         as source_tab,
       m.week,
       m.date,
       m.partner_et_id,
       (m.week - date '1899-12-30')::text || '+' || m.partner_et_id as week_partner,
       m.agent                                        as hawke_id,
       m.pitch                                        as pitch_status,
       case when u.up_date is not null then 'Yes' else 'No' end as moved_to_dto_ownnow,
       u.up_date                                      as dto_ownnow_alloc_date,
       u.up_product                                   as dto_ownnow_product,
       u.up_date - coalesce(m.date, m.week)           as days_after_pitch,
       coalesce(u.up_date, current_date)              as calls_checked_till,
       c.attempts,
       c.connects,
       case when c.connects > 0 then 'Yes' else 'No' end as connected
from m
left join u on u.week = m.week and u.partner_et_id = m.partner_et_id and u.agent is not distinct from m.agent
join c on c.week = m.week and c.partner_et_id = m.partner_et_id and c.agent is not distinct from m.agent
order by m.week, m.city, m.agent, m.partner_et_id
