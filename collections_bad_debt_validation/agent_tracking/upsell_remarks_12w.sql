-- Upsell_Remarks for [India Collections] Agent Tracking - SSOT (tab Upsell_Remarks, A1). Reporting DB (postgres).
-- Up-sell pitches agents logged in the city calling masterlists (mv_collections_calling_masterlist), last 12 weeks.
-- One row per week x pilot x agent, latest entry of the week. Column order kept the same as the old
-- 'sheet_remark(Manual)' tab, so Agent_Dash formulas read B = city, C = week, P = final take, R = agent.
-- final_take = 1 when the pitch is Interested / Converted for DTO or Own Now.
-- converted = 1 only when the pilot SWITCHED to D2O / Own Now (new allocation, previous allocation a different
--   product) on or after the remark date. The agent's 'Converted' disposition alone is not counted.
-- blank column (O) now holds the switch allocation date.
with m as (
  select distinct on (x.week, x.partner_et_id, x.agent)
         x.*
  from (
    select l.snapshot_date, l.city, l.week, l.date, l.partner_et_id,
           nullif(trim(regexp_replace(coalesce(l.agent_username, ''), '^@\s*', '')), '') as agent,
           l.agent_username, l.remarks, l.yesterday_remarks, l.call_status, l.collections_disposition,
           l.nd_disposition, l.critical_risk_disposition, l.zero_dp_pitch_disposition,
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
sw as (   -- switches to D2O / Own Now of these pilots
  select y.employee_id, y.ad, y.product_type from (
    select s.employee_id, s.allocation_date::date as ad, s.product_type,
           lag(s.product_type) over (partition by s.employee_id order by s.allocation_datetime, s.allocation_date) as prev
    from analytics.ssot_alloc_dealloc_full s
    where s.employee_id in (select partner_et_id from m)
  ) y
  where y.product_type in ('DTO', 'Own Now') and y.prev is not null and y.prev is distinct from y.product_type
),
cv as (
  select m.week, m.partner_et_id, m.agent, min(sw.ad) as conv_date
  from m join sw on sw.employee_id = m.partner_et_id and sw.ad >= coalesce(m.date, m.week)
  group by 1, 2, 3
)
select m.snapshot_date,
       m.city                                         as source_tab,
       m.week,
       m.date,
       m.agent_username,
       m.partner_et_id,
       m.remarks,
       m.yesterday_remarks,
       m.call_status,
       m.collections_disposition,
       m.nd_disposition,
       m.critical_risk_disposition,
       m.zero_dp_pitch_disposition,
       case when m.pitch ilike '%own%' then 'Own Now' else 'DTO' end as identified_pitch,
       cv.conv_date                                   as switch_alloc_date,
       1                                              as final_take,
       (m.week - date '1899-12-30')::text || '+' || m.partner_et_id as week_partner,
       m.agent                                        as hawke_id,
       m.pitch                                        as pitch_status,
       case when cv.conv_date is not null then 1 else 0 end as converted
from m
left join cv on cv.week = m.week and cv.partner_et_id = m.partner_et_id and cv.agent is not distinct from m.agent
order by m.week, m.city, m.agent, m.partner_et_id;
