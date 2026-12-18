-- Upsell_Alloc for [India Collections] Agent Tracking - SSOT (tab Upsell_Alloc, A1). Reporting DB (postgres).
-- Pilots who SWITCHED to D2O / Own Now in the last 12 weeks (analytics.ssot_alloc_dealloc_full):
-- an allocation with product DTO or Own Now whose previous allocation (same pilot) was a different product.
-- New joiners (no earlier allocation) are not switches and are left out.
-- Used to mark an up-sell form / remark as converted when a switch allocation happened on or after its date.
with t as (
  select s.employee_id, s.allocation_date::date as ad, s.allocation_datetime, s.product_type, s.car_number, s.city
  from analytics.ssot_alloc_dealloc_full s
  where s.employee_id in (select employee_id from analytics.ssot_alloc_dealloc_full
                          where allocation_date >= date_trunc('week', current_date)::date - 77
                            and product_type in ('DTO', 'Own Now'))
),
l as (
  select t.*, lag(t.product_type) over (partition by t.employee_id order by t.allocation_datetime, t.ad) as prev_product
  from t
)
select l.employee_id                                         as partner_et_id,
       l.ad                                                  as allocation_date,
       case when l.product_type = 'DTO' then 'D2O' else l.product_type end as new_product,
       l.prev_product,
       l.car_number,
       l.city
from l
where l.ad >= date_trunc('week', current_date)::date - 77
  and l.product_type in ('DTO', 'Own Now')
  and l.prev_product is not null
  and l.prev_product is distinct from l.product_type
order by l.ad, l.employee_id;
