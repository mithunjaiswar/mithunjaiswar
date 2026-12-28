WITH wk AS (
  SELECT date_trunc('week', current_date)::date AS cw,
         (date_trunc('week', current_date) - interval '7 days')::date AS lw
),
alloc AS (
  SELECT c.driver_id,
         c.allocation_date::date AS sd,
         COALESCE(cd.date, current_date)::date AS ed
  FROM car_allocation c
  LEFT JOIN car_deallocation cd ON cd.id = c.deallocation_id
  WHERE c.deactivation_date IS NULL
),
act AS (
  SELECT a.driver_id,
         bool_or(a.sd <= current_date AND a.ed >= wk.cw) AS cw_active,
         bool_or(a.sd <= wk.lw + 6 AND a.ed >= wk.lw) AS lw_active
  FROM alloc a
  CROSS JOIN wk
  WHERE a.ed >= wk.lw
  GROUP BY a.driver_id
)
,plan AS (
  SELECT dp.driver_id, pmt.name AS payment_model, bv.name AS business_vertical,
         ROW_NUMBER() OVER (PARTITION BY dp.driver_id ORDER BY dp.activation_date DESC, dp.id DESC) AS rn
  FROM deposit_plan dp
  LEFT JOIN common_utils_payment_model_types pmt ON pmt.id = dp.payment_model_id
  LEFT JOIN common_utils_business_vertical bv    ON bv.id = dp.business_vertical_id
)
SELECT ca.*,
       fd.employee_id,
       fcity.name AS city,
       CASE WHEN plan.payment_model = 'Drive To Earn - EIP' THEN 'EIP'
            WHEN plan.payment_model = 'Own Now' THEN 'Own Now'
            WHEN plan.payment_model = 'Drive To Own' AND plan.business_vertical = 'EV' THEN 'EV_D2O'
            WHEN plan.payment_model = 'Drive To Own' THEN 'D2O'
            WHEN plan.payment_model = 'Drive To Earn - Single' AND plan.business_vertical = 'EV' THEN 'EV'
            WHEN plan.payment_model = 'Drive To Earn - Single' THEN 'SINGLE'
            ELSE plan.payment_model END AS product_type,
       ag.hrms_id AS agent_ef_id,
       ag.name    AS agent_name,
       CASE WHEN act.cw_active THEN 'Yes' ELSE 'No' END AS active_current_week,
       CASE WHEN act.lw_active THEN 'Yes' ELSE 'No' END AS active_last_week,
       CASE WHEN act.cw_active OR act.lw_active THEN 'Active' ELSE 'Inactive' END AS active_cw_or_lw
FROM collection_driver_agent ca
LEFT JOIN fleet_driver fd     ON fd.id = ca.driver_id
LEFT JOIN fleet_city fcity    ON fcity.id = fd.city_id
LEFT JOIN everest_employee ag ON ag.id = ca.agent_id
LEFT JOIN act                 ON act.driver_id = ca.driver_id
LEFT JOIN plan                ON plan.driver_id = ca.driver_id AND plan.rn = 1
