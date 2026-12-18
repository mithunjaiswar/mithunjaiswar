-- Pilots that collections_bad_debt_mv marks EIP (eip_tag = 1 or product_type = 'EIP') in the latest hissab week,
-- but who today have exactly ONE open car allocation and its plan is NOT EIP. Run on reporting_db.
with wk as (select max(hissab_week) as w from analytics.collections_bad_debt_mv where for_collections = 1),
m as (
  select m.partner_etm, m.city, m.product_type, m.revenue_type, m.eip_tag, m.total_os
  from analytics.collections_bad_debt_mv m, wk
  where m.hissab_week = wk.w and m.for_collections = 1
    and (m.eip_tag = 1 or m.product_type = 'EIP')
),
oa as (
  select fd.employee_id, count(*) as open_cars,
         string_agg(distinct pm.name, ' | ') as current_plans,
         max(fc.car_number) as car_number
  from car_allocation ca
  join fleet_driver fd on fd.id = ca.driver_id
  left join fleet_car fc on fc.id = ca.car_id
  left join deposit_plan dp on dp.id = ca.deposit_plan_id
  left join common_utils_payment_model_types pm on pm.id = dp.payment_model_id
  where ca.deallocation_id is null and ca.deactivation_date is null
    and fd.employee_id in (select partner_etm from m)
  group by fd.employee_id
),
last_eip as (   -- latest allocation ever made on an EIP plan, and how long it lasted
  select distinct on (fd.employee_id) fd.employee_id, ca.allocation_date as eip_alloc_at, d.date as eip_dealloc_at,
         fc.car_number as eip_car
  from car_allocation ca
  join fleet_driver fd on fd.id = ca.driver_id
  join deposit_plan dp on dp.id = ca.deposit_plan_id
  join common_utils_payment_model_types pm on pm.id = dp.payment_model_id and pm.name like '%EIP%'
  left join car_deallocation d on d.id = ca.deallocation_id
  left join fleet_car fc on fc.id = ca.car_id
  where fd.employee_id in (select partner_etm from m)
  order by fd.employee_id, ca.allocation_date desc
)
select (select w from wk) as hissab_week, m.partner_etm as employee_id, m.city,
       m.product_type as mv_product_type, m.eip_tag as mv_eip_tag, m.revenue_type, m.total_os,
       oa.car_number as current_car, oa.current_plans,
       le.eip_car as last_eip_car, le.eip_alloc_at, le.eip_dealloc_at,
       round(extract(epoch from (coalesce(le.eip_dealloc_at, now()) - le.eip_alloc_at)) / 3600.0, 1) as eip_hours
from m
join oa on oa.employee_id = m.partner_etm
left join last_eip le on le.employee_id = m.partner_etm
where oa.open_cars = 1 and oa.current_plans not like '%EIP%'
order by m.city, m.partner_etm
