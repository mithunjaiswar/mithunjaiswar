with ls as (
  select distinct on (b.recovery_id) b.recovery_id, b.datetime as close_dt
  from recovery_status_logs b
  where b.recovery_status in ('complete','failed','cancelled')
    and b.datetime >= date '2026-06-01'
  order by b.recovery_id, b.id desc
)
select
  a.id as recovery_id,
  fcity.name as city,
  fcar.car_number,
  coalesce(ee.name, '') as agent_name,
  case when a.rec_tags_id = 111 then 'Completed' when a.rec_tags_id in (112,113) then 'Cancelled' else 'Pending' end as final_status,
  coalesce(a.cancel_reason, a.payment_reason, '') as status_reason,
  a.activation_date::date as start_date,
  case when a.rec_tags_id in (111,112,113) then coalesce(ls.close_dt, a.updated_at at time zone 'Asia/Kolkata')::date end as close_date,
  to_char(date_trunc('month', a.activation_date), 'YYYY-MM-DD') as start_month,
  case when a.rec_tags_id in (111,112,113) then to_char(date_trunc('month', coalesce(ls.close_dt, a.updated_at at time zone 'Asia/Kolkata')), 'YYYY-MM-DD') else '' end as close_month,
  to_char(now() at time zone 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') as last_updated
from recovery_cars a
left join ls on ls.recovery_id = a.id
left join fleet_car fcar on fcar.id = a.car_id
left join lateral (
  select fct.team_id from fleet_car_team fct
  where fct.car_id = a.car_id and fct.start_date <= a.activation_date
  order by fct.start_date desc limit 1
) team on true
left join fleet_team ft on ft.id = team.team_id
left join fleet_city fcity on fcity.id = ft.city_id
left join everest_employee ee on ee.id = a.recovery_agent_id
where a.activation_date >= date '2026-06-01'
   or ls.close_dt is not null
   or a.rec_tags_id not in (111,112,113)
order by a.id
