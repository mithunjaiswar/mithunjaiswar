WITH up AS (
select c.id, c.call_date, c.driver_id, c.city_id, c.agent_id, c.channel, c.status, c.attempts AS crm_attempts, c.category_id, c.tags,
       c.pushed_at, c.last_call_at, c.disposed_at
from collection_call c
where c.call_date >= current_date - 7 and c.call_date <= current_date
  and c.is_deleted = 0
  and c.channel <> 'nc'
),
tg AS (
select up.id, '|' || string_agg(cc.name, '|' order by cc.id) || '|' AS logic
from up
cross join lateral jsonb_array_elements(case when up.tags like '[%' then up.tags::jsonb else '[]'::jsonb end) e
join collection_category cc on cc.id = (e->>'category_id')::bigint
group by up.id
),
dr AS (
select fd.id AS driver_id, fd.employee_id AS et_id
from fleet_driver fd
where fd.id in (select driver_id from up)
),
cd AS (
select k.partner_et_id, k.date, sum(k.attempt_count) AS attempts, sum(k.connect_count) AS connects, sum(k.total_call_duration) AS talk_sec,
       (array_agg(k.last_subdisposition order by k.last_attempt_time desc nulls last) filter (where coalesce(k.last_subdisposition, '') <> ''))[1] AS last_dispo
from collections_calling_data_raw k
where k.date >= current_date - 7 and k.date <= current_date
group by 1, 2
)
select to_char(up.call_date, 'YYYY-MM-DD') AS upload_date,
       coalesce(fc.name, '-') AS city,
       dr.et_id,
       up.driver_id,
       coalesce(tg.logic, '|' || coalesce(mc.name, '-') || '|') AS upload_logic,
       coalesce(mc.name, '-') AS main_category,
       case when tg.logic like '%|Critical_Risk|%' then 'Yes' else 'No' end AS critical_risk,
       up.channel,
       up.status,
       coalesce(ag.hrms_id, 'No agent') AS agent_ef_id,
       coalesce(ag.name, 'No agent') AS agent_name,
       coalesce(cd.attempts, 0) AS attempts,
       coalesce(cd.connects, 0) AS connects,
       case when coalesce(cd.attempts, 0) > 0 then 1 else 0 end AS attempted,
       case when coalesce(cd.connects, 0) > 0 then 1 else 0 end AS connected,
       round(coalesce(cd.talk_sec, 0) / 60.0, 1) AS talk_min,
       coalesce(cd.last_dispo, '-') AS last_ameyo_dispo,
       coalesce(to_char(up.last_call_at, 'YYYY-MM-DD HH24:MI'), '-') AS last_call_at,
       to_char(current_date - 7, 'YYYY-MM-DD') || ' to ' || to_char(current_date, 'YYYY-MM-DD') AS data_window,
       to_char(now() at time zone 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS last_updated
from up
left join tg on tg.id = up.id
left join dr on dr.driver_id = up.driver_id
left join fleet_city fc on fc.id = up.city_id
left join collection_category mc on mc.id = up.category_id
left join everest_employee ag on ag.id = up.agent_id
left join cd on cd.partner_et_id = dr.et_id and cd.date = up.call_date
order by up.call_date, 2, dr.et_id