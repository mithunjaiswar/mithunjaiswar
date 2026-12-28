WITH cars AS MATERIALIZED (
  SELECT c.car_number
  FROM fleet_car c
  WHERE c.purchase_date >= DATE '2026-04-01'
),
alloc AS MATERIALIZED (
  SELECT DISTINCT ON (s.car_number) s.car_number, s.employee_id, s.driver_id, s.product_type
  FROM analytics.ssot_alloc_dealloc_full s
  WHERE s.car_number IN (SELECT car_number FROM cars)
    AND s.allocation_date::date <= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
    AND s.jama_date::date >= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
  ORDER BY s.car_number, s.allocation_datetime DESC
),
ag AS MATERIALIZED (
  SELECT DISTINCT ON (c.driver_id) c.driver_id, e.employee_id AS agent_ef_id, e.name AS agent_name
  FROM collection_driver_agent c
  LEFT JOIN everest_employee e ON e.id = c.agent_id
  WHERE c.is_active = 1 AND COALESCE(c.is_deleted, 0) = 0 AND c.driver_id IN (SELECT driver_id FROM alloc)
  ORDER BY c.driver_id, c.id DESC
),
cr AS MATERIALIZED (
  SELECT r.partner_et_id, r.date, r.attempt_count, r.connect_count, r.last_attempt_time, r.last_subdisposition
  FROM public.collections_calling_data_raw r
  WHERE r.date >= (NOW() AT TIME ZONE 'Asia/Kolkata')::date - 6
    AND r.partner_et_id IN (SELECT employee_id FROM alloc)
),
cl AS MATERIALIZED (
  SELECT partner_et_id,
         SUM(CASE WHEN date = (NOW() AT TIME ZONE 'Asia/Kolkata')::date THEN attempt_count ELSE 0 END) AS att_today,
         SUM(CASE WHEN date = (NOW() AT TIME ZONE 'Asia/Kolkata')::date THEN connect_count ELSE 0 END) AS con_today,
         SUM(attempt_count) AS att_7d,
         SUM(connect_count) AS con_7d,
         MAX(last_attempt_time) AS last_call
  FROM cr
  GROUP BY partner_et_id
),
ld AS MATERIALIZED (
  SELECT DISTINCT ON (partner_et_id) partner_et_id, last_subdisposition
  FROM cr
  WHERE COALESCE(last_subdisposition, '') <> ''
  ORDER BY partner_et_id, last_attempt_time DESC NULLS LAST
)
SELECT
  a.car_number,
  a.employee_id AS partner_etm,
  COALESCE(fd.name, '') AS partner_name,
  COALESCE(a.product_type, '') AS product_type,
  COALESCE(g.agent_ef_id, '') AS agent_ef_id,
  COALESCE(g.agent_name, 'Not mapped') AS agent_name,
  CASE WHEN COALESCE(cl.att_today, 0) > 0 THEN 'Yes' ELSE 'No' END AS called_today,
  CASE WHEN COALESCE(cl.con_today, 0) > 0 THEN 'Yes' ELSE 'No' END AS connected_today,
  COALESCE(cl.att_7d, 0) AS calls_last_7d,
  COALESCE(cl.con_7d, 0) AS connects_last_7d,
  COALESCE(TO_CHAR(cl.last_call, 'YYYY-MM-DD HH24:MI'), '') AS last_call_time,
  COALESCE(ld.last_subdisposition, '') AS last_disposition,
  TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS last_updated
FROM alloc a
LEFT JOIN ag g ON g.driver_id = a.driver_id
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
LEFT JOIN cl ON cl.partner_et_id = a.employee_id
LEFT JOIN ld ON ld.partner_et_id = a.employee_id
ORDER BY a.car_number
