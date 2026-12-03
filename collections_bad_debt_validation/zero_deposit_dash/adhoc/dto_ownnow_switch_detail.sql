with t as (
  select s.employee_id, s.allocation_date::date as ad, s.allocation_datetime, s.product_type, s.car_number, s.city,
         s.category, s.jama_date::date as jd, coalesce(s.sd_amount, 0) as sd_amount
  from analytics.ssot_alloc_dealloc_full s
  where s.employee_id in (select employee_id from analytics.ssot_alloc_dealloc_full
                          where allocation_date >= date_trunc('week', current_date)::date - 77
                            and product_type in ('DTO', 'Own Now'))
),
l as (
  select t.*,
         lag(t.product_type) over (partition by t.employee_id order by t.allocation_datetime, t.ad) as prev_product,
         lag(t.ad) over (partition by t.employee_id order by t.allocation_datetime, t.ad) as prev_alloc_date,
         lag(t.jd) over (partition by t.employee_id order by t.allocation_datetime, t.ad) as prev_jama_date
  from t
),
f as materialized (
  select l.*
  from l
  where l.ad >= date_trunc('week', current_date)::date - 77
    and l.product_type in ('DTO', 'Own Now')
    and l.prev_product is not null
    and l.prev_product is distinct from l.product_type
    and l.category is distinct from 'New Join'
),
d as (
  select f.employee_id, f.allocation_datetime, coalesce(sum(dr.amount), 0) as bal
  from f
  left join mv_deposits_raw dr on dr.employee_id = f.employee_id and dr.date <= f.ad
       and dr.deposit_type::text <> all (array['OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW']::text[])
  group by f.employee_id, f.allocation_datetime
),
c as (
  select f.employee_id, f.allocation_datetime,
         coalesce(sum(cd.attempt_count), 0) as attempts,
         coalesce(sum(cd.connect_count), 0) as connects
  from f
  left join collections_calling_data_raw cd
         on cd.partner_et_id = f.employee_id and cd.date >= f.ad - 7 and cd.date <= f.ad
  group by f.employee_id, f.allocation_datetime
)
select date_trunc('week', f.ad)::date                         as allocation_week,
       f.employee_id                                          as partner_et_id,
       f.ad                                                   as allocation_date,
       f.category                                             as allocation_category,
       case when f.product_type = 'DTO' then 'D2O' else f.product_type end as new_product,
       f.prev_product,
       f.prev_alloc_date,
       f.prev_jama_date,
       case when f.prev_jama_date is null or f.prev_jama_date >= f.ad then 0
            else f.ad - f.prev_jama_date end                  as gap_days,
       round(greatest(d.bal, f.sd_amount))                    as deposit_at_allocation,
       c.attempts,
       c.connects,
       case when c.connects > 0 then 'Yes' else 'No' end      as connected,
       f.car_number,
       f.city
from f
join d on d.employee_id = f.employee_id and d.allocation_datetime is not distinct from f.allocation_datetime
join c on c.employee_id = f.employee_id and c.allocation_datetime is not distinct from f.allocation_datetime
order by f.ad, f.employee_id
