with a as (
  select distinct on (s.employee_id) s.employee_id, s.driver_id, s.city, s.business_vertical_name, s.payment_model_name,
    s.product_type, s.fuel_type, s.allocation_date, s.allocation_datetime, s.first_allocation_date, s.category, s.car_number
  from analytics.ssot_alloc_dealloc_full s
  where s.allocation_date <= current_date - 1
    and coalesce(s.jama_date, date '9999-12-31') > current_date - 1
    and s.employee_id is not null
  order by s.employee_id, s.allocation_date desc, s.allocation_datetime desc
),
g as (
  select distinct on (c.driver_id) c.driver_id, c.agent_id, e.name as agent_name, e.employee_id as agent_emp_id
  from collection_driver_agent c
  left join everest_employee e on e.id = c.agent_id
  where c.is_active = 1 and coalesce(c.is_deleted, 0) = 0 and c.driver_id in (select driver_id from a)
  order by c.driver_id, c.id desc
),
d as (
  select r.employee_id, sum(r.amount) as dep
  from mv_deposits_raw r
  where r.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW','SD_TO_OWNNOW']::text[])
    and r.employee_id in (select employee_id from a)
  group by 1
)
select
  current_date - 1 as as_of_date,
  a.employee_id,
  a.driver_id,
  coalesce(f.name, '') as pilot_name,
  a.city,
  case when a.business_vertical_name = 'EV' or a.fuel_type ilike 'ev%' then 'EV'
       when a.payment_model_name = 'Drive To Earn - EIP' then 'EIP'
       when a.product_type = 'DTO' then 'DTO'
       when a.product_type = 'Own Now' then 'OWN NOW'
       else 'LEASING' end as product_group,
  concat_ws(' | ', a.business_vertical_name, a.payment_model_name) as product_detail,
  a.car_number,
  a.allocation_date as latest_alloc_date,
  a.first_allocation_date,
  a.category as latest_alloc_category,
  greatest(coalesce(d.dep, 0), 0)::int as deposit_now,
  case when coalesce(d.dep, 0) <= 0 then '0 SD' when d.dep <= 1000 then '1K SD' when d.dep <= 2000 then '2K SD'
       when d.dep <= 3000 then '3K SD' else '3K+ SD' end as sd_bucket,
  g.agent_id as db_agent_id,
  coalesce(g.agent_name, '') as db_agent_name,
  to_char(a.allocation_datetime, 'YYYY-MM-DD HH24:MI:SS') as latest_alloc_time,
  to_char(now() at time zone 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') as last_updated
from a
left join d on d.employee_id = a.employee_id
left join g on g.driver_id = a.driver_id
left join fleet_driver f on f.id = a.driver_id
where (select 1 / (count(*) / 5000) from a) is not null
order by a.city, product_group, a.employee_id
