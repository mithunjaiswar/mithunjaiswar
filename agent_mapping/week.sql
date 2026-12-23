with a as (
  select distinct on (s.employee_id) s.employee_id, s.driver_id, s.city, s.business_vertical_name, s.payment_model_name,
    s.product_type, s.fuel_type, s.allocation_date, s.allocation_datetime, s.category, s.car_number, s.jama_date, s.username
  from analytics.ssot_alloc_dealloc_full s
  where s.allocation_date between date_trunc('week', current_date - 1)::date and current_date - 1
    and s.employee_id is not null
  order by s.employee_id, s.allocation_date desc, s.allocation_datetime desc
),
d as (
  select r.employee_id, sum(r.amount) as dep
  from mv_deposits_raw r
  where r.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW','SD_TO_OWNNOW']::text[])
    and r.employee_id in (select employee_id from a)
  group by 1
)
select
  a.allocation_date as alloc_date,
  to_char(a.allocation_datetime, 'YYYY-MM-DD HH24:MI:SS') as alloc_time,
  a.employee_id,
  a.driver_id,
  coalesce(f.name, '') as pilot_name,
  a.city,
  case when a.business_vertical_name = 'EV' or a.fuel_type ilike 'ev%' then 'EV'
       when a.payment_model_name = 'Drive To Earn - EIP' then 'EIP'
       when a.product_type = 'DTO' then 'DTO'
       when a.product_type = 'Own Now' then 'OWN NOW'
       else 'LEASING' end as product_group,
  a.category as alloc_category,
  a.car_number,
  case when coalesce(d.dep, 0) <= 0 then '0 SD' when d.dep <= 1000 then '1K SD' when d.dep <= 2000 then '2K SD'
       when d.dep <= 3000 then '3K SD' else '3K+ SD' end as sd_bucket,
  case when coalesce(a.jama_date, date '9999-12-31') > current_date - 1 then 'Active' else 'Jama' end as car_status,
  to_char(now() at time zone 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') as last_updated,
  coalesce(a.username, '') as alloc_username
from a
left join d on d.employee_id = a.employee_id
left join fleet_driver f on f.id = a.driver_id
order by a.city, a.allocation_datetime, a.employee_id
