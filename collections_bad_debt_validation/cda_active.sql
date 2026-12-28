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
,prod AS (
  SELECT DISTINCT ON (m.partner_etm) m.partner_etm, m.product_type
  FROM analytics.collections_bad_debt_mv m
  WHERE m.hissab_week >= current_date - 60
  ORDER BY m.partner_etm, m.hissab_week DESC
)
SELECT ca.*,
       fd.employee_id,
       fcity.name AS city,
       prod.product_type,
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
LEFT JOIN prod                ON prod.partner_etm = fd.employee_id
