WITH wk AS (
  SELECT date_trunc('week', current_date)::date AS cw,
         (date_trunc('week', current_date) - interval '7 days')::date AS lw
),
act AS (
  SELECT s.employee_id,
         bool_or(s.allocation_date <= current_date
                 AND coalesce(s.jama_date, current_date) >= wk.cw) AS cw_active,
         bool_or(s.allocation_date <= wk.lw + 6
                 AND coalesce(s.jama_date, current_date) >= wk.lw) AS lw_active
  FROM analytics.ssot_alloc_dealloc_base s
  CROSS JOIN wk
  WHERE coalesce(s.jama_date, current_date) >= wk.lw
  GROUP BY s.employee_id
)
SELECT ca.*,
       fd.employee_id,
       ag.hrms_id AS agent_ef_id,
       ag.name    AS agent_name,
       CASE WHEN act.cw_active THEN 'Yes' ELSE 'No' END AS active_current_week,
       CASE WHEN act.lw_active THEN 'Yes' ELSE 'No' END AS active_last_week,
       CASE WHEN act.cw_active OR act.lw_active THEN 'Active' ELSE 'Inactive' END AS active_cw_or_lw
FROM collection_driver_agent ca
LEFT JOIN fleet_driver fd     ON fd.id = ca.driver_id
LEFT JOIN everest_employee ag ON ag.id = ca.agent_id
LEFT JOIN act                 ON act.employee_id = fd.employee_id
