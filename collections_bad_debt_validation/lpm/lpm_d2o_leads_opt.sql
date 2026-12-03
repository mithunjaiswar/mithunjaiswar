-- LPM (Central - LPM_DTO / Own Now) > D2O_Leads in one query (Superset).
-- Same logic as sheet: Active_Pilots (DB) + formula cols V:AV + referral_cohorts + calling_data + D2O_Leads filter.
-- Manual sheet tables are inlined as small UNION ALL selects: Own_Now_Rental col "Wagon R 2023", Ameyo Lead Ids, filter.
-- Support_Interested_leads (manual list, not in DB) -> treated as 0.
with act as (
  select employee_id,
         max(city) filter (where product_type in ('DTO', 'Own Now', 'leasing')) as city,
         string_agg(distinct case when business_vertical_id = 2 and payment_model_id = 6 then 'DTO EV'
                                  else product_type end, ' | ') filter (where product_type in ('DTO', 'Own Now', 'leasing')) as product_type,
         string_agg(distinct fuel_type, ' | ') filter (where product_type in ('DTO', 'Own Now', 'leasing')) as fuel_type,
         max(car_number) filter (where product_type in ('DTO', 'Own Now', 'leasing')) as ssot_car_number,
         max(car_id) filter (where product_type in ('DTO', 'Own Now', 'leasing')) as ssot_car_id,
         (array_agg(standardized_model order by allocation_date desc) filter (where product_type in ('DTO', 'Own Now', 'leasing')))[1] as standardized_model,
         bool_or(product_type in ('DTO', 'Own Now', 'leasing')) as is_lpm,
         bool_or(cars_as_of_day_end > 1) as is_eip
  from analytics.ssot_alloc_dealloc_full
  where jama_date > current_date
    and employee_id is not null
  group by employee_id
),
sg as (
  select * from act where is_lpm and not is_eip
),
ids as (
  select s.employee_id, fd.id as fd_id, fd.name
  from sg s join fleet_driver fd on fd.employee_id = s.employee_id
),
nm as (
  select distinct on (employee_id) employee_id, name from ids order by employee_id, fd_id desc
),
cur as (
  select distinct on (i.employee_id) i.employee_id, cl.car_id, fcar.car_number, cl.allocation_date::date as car_alloc_date
  from ids i
  join car_allocation cl on cl.driver_id = i.fd_id
  join fleet_car fcar on fcar.id = cl.car_id
  where cl.deallocation_id is null and cl.deactivation_date is null
  order by i.employee_id, cl.allocation_date desc
),
lead as (
  select i.employee_id, max(ld.lead_id) as lead_id
  from ids i join crm.lead_driver ld on ld.hawkeye_driver_id = i.fd_id
  where coalesce(ld.is_deleted, 0) = 0
  group by i.employee_id
),
ph as (
  select distinct on (i.employee_id) i.employee_id, dr.payment_habit
  from ids i join driver_repayment_habit dr on dr.driver_id = i.fd_id
  where dr.payment_habit is not null and dr.deactivation_date is null
    and dr.week_start_date >= current_date - 56
    and dr.created_at >= current_date - 70  -- hypertable time column -> chunk pruning
  order by i.employee_id, dr.week_start_date desc, dr.updated_at desc nulls last, dr.id desc
),
cc as (
  select s.employee_id,
         coalesce(c.car_id, s.ssot_car_id::bigint) as car_id,
         coalesce(c.car_number, s.ssot_car_number) as car_number
  from sg s left join cur c on c.employee_id = s.employee_id
),
sd as (
  select i.employee_id, sum(x.amt) as current_sd
  from ids i
  join (
    select sd2.driver_id, sum(a.amount) as amt
    from driver_security_deposit_transactions a
    join driver_security_deposit sd2 on sd2.id = a.driver_security_deposit_id
    where a.approved_by_id is not null and a.payment_order_id is not null and a.amount > 0
      and sd2.driver_id in (select fd_id from ids)
    group by sd2.driver_id
    union all
    select dsda.driver_id, sum(dsda.amount) from driver_security_deposit_adjustment dsda
    where dsda.deactivation_date is null and dsda.driver_id in (select fd_id from ids)
    group by dsda.driver_id
  ) x on x.driver_id = i.fd_id
  group by i.employee_id
),
cy as (
  select car_id::bigint as car_id, extract(year from min(first_allocation))::int as model_year
  from public.ssot_total_cars where car_id in (select car_id from cc) group by car_id
),
ct as (
  select distinct on (car_id) car_id, total_tenure, car_max_tenure
  from car_tenure where car_id in (select car_id from cc)
  order by car_id, coalesce(updated_at, created_at) desc
),
-- Rental_Guide (active rates, min_trips = 0); model key = car_type without '-'
rg as (
  select distinct ctn.name as city, replace(r.car_type, '-', '') as model_key, r.rent, r.driver_type, t.business_vertical
  from fleet_leasing_rentalguide r
  left join fleet_company_loc fc on r.loc_id = fc.id
  left join fleet_city ctn on ctn.id = fc.city_id
  left join (select a.id, c.name as business_vertical
             from common_utils_business_vertical_and_payment_model_mapping a
             left join common_utils_business_vertical c on a.business_vertical_id = c.id) t
         on r.vertical_payment_id = t.id
  where r.end_date is null and r.min_trips = 0
),
rgs as (
  select city, model_key, business_vertical, sum(rent) as current_rent
  from rg where driver_type = 'SINGLE'
  group by city, model_key, business_vertical
),
-- Own_Now_Rental sheet, column "Wagon R 2023"
onr as (
  select 'Mumbai' as city, 975 as on_rent union all select 'Pune', 950 union all select 'Chennai', 1000
  union all select 'Kolkata', 975 union all select 'Hyderabad', 1000 union all select 'Bangalore', 950
  union all select 'Delhi NCR', 950
),
-- Ameyo Lead Ids sheet
amy as (
  select 'Bangalore' as city, 31239 as ameyo_lead_id, 907 as ameyo_campaign_id
  union all select 'Chennai', 31245, 651 union all select 'Delhi NCR', 31240, 843
  union all select 'Hyderabad', 31241, 523 union all select 'Kolkata', 31242, 903
  union all select 'Mumbai', 31243, 886 union all select 'Pune', 31244, 905
),
-- referral_cohorts
rf as (
  select r.driver_id, r.id as referral_id, r.onboarded_driver_id, r.created_at::date as ref_date
  from public.referral_driver_referrals r
  where r.entity_type = 'DRIVER' and r.driver_id in (select fd_id from ids)
),
rconv as (
  select s.driver_id, max(s.allocation_date) as last_alloc_date
  from analytics.ssot_alloc_dealloc_full s
  where s.driver_id in (select onboarded_driver_id from rf where onboarded_driver_id is not null)
  group by s.driver_id
),
ragg as (
  select i.employee_id,
         count(*) filter (where f.ref_date <  current_date - 15) as before_15d,
         count(*) filter (where f.ref_date >= current_date - 15) as last_15d,
         count(*) filter (where f.ref_date >= current_date - 15 and c.last_alloc_date >= f.ref_date) as conv_15d
  from ids i
  join rf f on f.driver_id = i.fd_id
  left join rconv c on c.driver_id = f.onboarded_driver_id
  group by i.employee_id
),
-- calling_data (last 15 days, LPM campaigns)
cd as (
  select lch.lead_id, lch.call_start_time, lch.call_start_time::date as call_date, lch.call_back_time,
         lch.ameyo_disposition, 1 as attempted, 'lch' as mapper
  from crm.lead_callhistory lch
  where lch.created_at_date >= current_date - interval '15 days'
    and lch.campaign_id in (216,231,287,322,337,339,341,376,377,379,383,385,390,393)
  union all
  select lcn.lead_id, lcn.call_start_time, lcn.call_start_time::date, null,
         null, case when lcn.call_type = 'Outgoing' then 1 else 0 end, 'lcn'
  from crm.lead_callhistory_nc lcn
  where lcn.created_at_date >= current_date - interval '15 days'
    and lcn.campaign_id in (216,231,287,322,337,339,341,376,377,379,383,385,390,393)
),
cl_last as (
  select distinct on (lead_id) lead_id, ameyo_disposition as last_disp, call_date as last_disp_date,
         case when call_back_time like '____-__-__%' then cast(left(call_back_time, 10) as date) end as schedule_date
  from cd where mapper = 'lch'
  order by lead_id, call_start_time desc
),
cl_days as (
  select lead_id, count(distinct call_date) as attempt_days
  from cd
  where attempted = 1 and call_date >= date_trunc('week', current_date)::date
  group by lead_id
),
base as (
  select s.employee_id, l.lead_id, s.city, s.product_type, s.fuel_type, n.name,
         greatest(coalesce(sd.current_sd, 0), 0) as current_sd,
         p.payment_habit,
         replace(s.standardized_model || coalesce('-' || cy.model_year, ''), '-', ' ') as model_key,
         ct.total_tenure, ct.car_max_tenure
  from sg s
  join cc on cc.employee_id = s.employee_id
  left join lead l on l.employee_id = s.employee_id
  left join cy on cy.car_id = cc.car_id
  left join sd on sd.employee_id = s.employee_id
  left join ph p on p.employee_id = s.employee_id
  left join nm n on n.employee_id = s.employee_id
  left join ct on ct.car_id = cc.car_id
),
calc as (
  select b.*,
         case when b.product_type = 'Own Now' then null else b.car_max_tenure - b.total_tenure end as tenure_left,
         case when b.product_type = 'Own Now' then null
              when b.city in ('Mumbai', 'Delhi NCR') then 40000 else 50000 end as max_deposit,
         case when b.product_type = 'Own Now' then null else rgs.current_rent end as current_rent,
         case when b.product_type = 'Own Now' then null else onr.on_rent end as on_rent,
         cl.last_disp, cl.last_disp_date, cl.schedule_date,
         coalesce(cdd.attempt_days, 0) as attempt_days,
         case when g.employee_id is null then 'Never ever referred'
              when g.before_15d > 0 and g.last_15d = 0 then 'Referred earlier but not in last 15 days'
              when g.last_15d > 0 and g.conv_15d = 0 then 'Referred in last 15 days but not yet converted'
              when g.last_15d > 0 and g.conv_15d > 0 then 'Referred in last 15 days and converted'
         end as referral_category
  from base b
  left join onr on onr.city = b.city
  left join rgs on rgs.city = b.city and rgs.model_key = b.model_key
               and rgs.business_vertical = case b.product_type when 'DTO' then 'D2O' when 'leasing' then 'Renting Cars' end
  left join cl_last cl on cl.lead_id = b.lead_id
  left join cl_days cdd on cdd.lead_id = b.lead_id
  left join ragg g on g.employee_id = b.employee_id
),
fin as (
  select c.*,
         c.product_type || ' Leads' as category,
         c.max_deposit - c.current_sd as sd_topup,
         c.current_rent * c.tenure_left as total_dto_rental,
         round(14 * 30.4 * c.on_rent) as total_on_rental,
         round(c.current_rent * c.tenure_left - round(14 * 30.4 * c.on_rent)) as rental_saving,
         case when coalesce(c.tenure_left, 0) > 427 then 0 else 1 end as valid,
         case when c.last_disp in ('Not Interested', 'Not eligible') then 1 else 0 end as not_interested,
         case when c.last_disp in ('Interested', 'Follow Up') then 0
              when c.attempt_days > 2 then 1 else 0 end as attempt_days_filter,
         0 as support_interested
  from calc c
),
ex as (
  select f.*,
         case when f.payment_habit = 'Defaulter' then 1
              else (case when f.not_interested > 0 and f.last_disp_date >= current_date - 10 then 1 else 0 end)
                 + (case when f.schedule_date < current_date then 1 else 0 end)
                 + (case when f.attempt_days_filter > 0 then 1 else 0 end)
         end as exclude_filter
  from fin f
),
fx as (
  select e.*, case when e.product_type = 'Own Now' then 0 else e.valid + e.exclude_filter end as final_exclude
  from ex e
)
select current_date as lead_generation_date,
       fx.name,
       fx.lead_id,
       'na' as referral_name,
       fx.city as locality,
       'CNG' as product,
       amy.ameyo_lead_id,
       amy.ameyo_campaign_id,
       row_number() over (partition by fx.city order by fx.product_type, fx.employee_id) as fetch_order_seq,
       case when fx.support_interested > 0
            then fx.employee_id || ' - Interested Lead - ' || fx.category || ' - ' || coalesce(fx.referral_category, '')
            else fx.employee_id || ' - ' || fx.category || ' - ' || coalesce(fx.referral_category, '') end as notes,
       -- extra detail for checking
       fx.employee_id, fx.product_type, fx.payment_habit, fx.current_sd, fx.max_deposit, fx.sd_topup,
       fx.tenure_left, fx.current_rent, fx.on_rent, fx.rental_saving, fx.last_disp, fx.last_disp_date,
       fx.schedule_date, fx.attempt_days, fx.valid, fx.exclude_filter
from fx
left join amy on amy.city = fx.city
where fx.final_exclude = 0
  and fx.fuel_type = 'CNG'
  and fx.lead_id is not null
order by fx.city, fx.product_type, fx.employee_id
