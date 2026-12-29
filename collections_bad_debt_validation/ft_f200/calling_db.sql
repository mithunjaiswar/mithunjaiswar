WITH cars AS MATERIALIZED (
  SELECT c.car_number
  FROM fleet_car c
  WHERE c.purchase_date >= DATE '2026-04-01'
),
alloc AS MATERIALIZED (
  SELECT DISTINCT ON (s.car_number) s.car_number, s.employee_id, s.driver_id, s.product_type, s.allocation_date::date AS alloc_date
  FROM analytics.ssot_alloc_dealloc_full s
  WHERE s.car_number IN (SELECT car_number FROM cars)
    AND s.allocation_date::date <= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
    AND s.jama_date::date >= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
  ORDER BY s.car_number, s.allocation_datetime DESC
),
ag AS MATERIALIZED (
  SELECT DISTINCT ON (c.driver_id) c.driver_id, e.employee_id AS agent_ef_id, e.name AS agent_name,
         CASE WHEN e.is_active = 1 AND COALESCE(e.is_deleted, 0) = 0 THEN 'Active' ELSE 'Inactive' END AS agent_status
  FROM collection_driver_agent c
  LEFT JOIN everest_employee e ON e.id = c.agent_id
  WHERE c.is_active = 1 AND COALESCE(c.is_deleted, 0) = 0 AND c.driver_id IN (SELECT driver_id FROM alloc)
  ORDER BY c.driver_id, c.id DESC
),
ml AS MATERIALIZED (
  SELECT DISTINCT ON (m.partner_et_id) m.partner_et_id, m.lead_id, m.car_count, m.current_week_uber_trips
  FROM mv_collections_calling_masterlist m
  WHERE m.partner_et_id IN (SELECT employee_id FROM alloc)
  ORDER BY m.partner_et_id, m.snapshot_date DESC
),
bd AS MATERIALIZED (
  SELECT DISTINCT ON (b.partner_etm) b.partner_etm, b.lead_id
  FROM analytics.collections_bad_debt_mv b
  WHERE b.partner_etm IN (SELECT employee_id FROM alloc)
  ORDER BY b.partner_etm, b.hissab_week DESC
),
tr AS MATERIALIZED (
  SELECT t.car_number, SUM(t.trips) AS trips
  FROM fleet_dailytrip t
  WHERE t.car_number IN (SELECT car_number FROM alloc)
    AND t.date >= DATE_TRUNC('week', (NOW() AT TIME ZONE 'Asia/Kolkata')::date)::date
    AND COALESCE(t.is_deleted, 0) = 0
  GROUP BY t.car_number
),
cc AS MATERIALIZED (
  SELECT x.employee_id, COUNT(DISTINCT x.car_number) AS cars
  FROM analytics.ssot_alloc_dealloc_full x
  WHERE x.employee_id IN (SELECT employee_id FROM alloc)
    AND x.allocation_date::date <= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
    AND x.jama_date::date >= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
  GROUP BY x.employee_id
)
SELECT
  a.car_number,
  TO_CHAR(a.alloc_date, 'DD Mon YYYY') AS allocated_from,
  a.employee_id AS partner_etm,
  COALESCE(fd.name, '') AS partner_name,
  COALESCE(ml.lead_id, bd.lead_id)::text AS lead_id,
  COALESCE(g.agent_name, 'Not mapped') AS agent_name,
  COALESCE(g.agent_ef_id, '') AS agent_ef_id,
  COALESCE(g.agent_status, '') AS agent_status,
  COALESCE(cc.cars, 0) AS cars_with_partner,
  COALESCE(tr.trips, 0) AS uber_trips_this_week,
  COALESCE(a.product_type, '') AS product_type,
  TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS last_updated
FROM alloc a
LEFT JOIN ag g ON g.driver_id = a.driver_id
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
LEFT JOIN ml ON ml.partner_et_id = a.employee_id
LEFT JOIN bd ON bd.partner_etm = a.employee_id
LEFT JOIN cc ON cc.employee_id = a.employee_id
LEFT JOIN tr ON tr.car_number = a.car_number
ORDER BY a.car_number
