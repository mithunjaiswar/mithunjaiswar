WITH cars AS MATERIALIZED (
  SELECT f.car_number, f.car_model, f.purchase_date::date AS reg_date, f.first_trip_date::date AS ft_date,
         COALESCE(f.total_uber_trips, 0)::int AS total_trips
  FROM analytics.fleet_car_details f
  WHERE f.purchase_date >= DATE '2026-04-01' AND f.first_trip_date IS NOT NULL AND COALESCE(f.total_uber_trips, 0) < 200
),
alloc AS MATERIALIZED (
  SELECT DISTINCT ON (s.car_number) s.car_number, s.employee_id, s.driver_id, s.city, s.product_type,
         s.standardized_model, s.allocation_date::date AS alloc_date
  FROM analytics.ssot_alloc_dealloc_full s
  WHERE s.car_number IN (SELECT car_number FROM cars)
    AND s.allocation_date::date <= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
    AND s.jama_date::date >= (NOW() AT TIME ZONE 'Asia/Kolkata')::date
  ORDER BY s.car_number, s.allocation_datetime DESC
),
ag AS MATERIALIZED (
  SELECT DISTINCT ON (c.driver_id) c.driver_id, e.employee_id AS agent_employee_id, e.name AS agent_name
  FROM collection_driver_agent c
  LEFT JOIN everest_employee e ON e.id = c.agent_id
  WHERE c.is_active = 1 AND COALESCE(c.is_deleted, 0) = 0 AND c.driver_id IN (SELECT driver_id FROM alloc)
  ORDER BY c.driver_id, c.id DESC
)
SELECT
  a.employee_id AS et_id,
  COALESCE(g.agent_employee_id, '') AS agent_employee_id,
  COALESCE(g.agent_name, '') AS agent_name,
  COALESCE(fd.name, '') AS pilot_name,
  a.city,
  c.car_number,
  COALESCE(a.standardized_model, c.car_model) AS car_model,
  CASE WHEN COALESCE(a.standardized_model, c.car_model) ILIKE ANY (ARRAY['%dzire%', '%rumion%', '%glanza%']) THEN 'In offer model' ELSE 'Not in offer' END AS offer_model,
  a.product_type,
  TO_CHAR(a.alloc_date, 'YYYY-MM-DD') AS alloc_date,
  TO_CHAR(c.reg_date, 'YYYY-MM-DD') AS reg_date,
  (NOW() AT TIME ZONE 'Asia/Kolkata')::date - a.alloc_date AS days_since_alloc,
  TO_CHAR(c.ft_date, 'YYYY-MM-DD') AS ft_date,
  (NOW() AT TIME ZONE 'Asia/Kolkata')::date - c.ft_date AS days_since_ft,
  c.total_trips,
  200 - c.total_trips AS trips_left_for_200,
  'FT200 Pending' AS status,
  TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') AS last_updated
FROM cars c
JOIN alloc a ON a.car_number = c.car_number
LEFT JOIN ag g ON g.driver_id = a.driver_id
LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
ORDER BY a.city, offer_model, c.ft_date, c.car_number
