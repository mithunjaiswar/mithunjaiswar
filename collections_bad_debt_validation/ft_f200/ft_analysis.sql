WITH c AS (SELECT fc.id AS car_id, fc.car_number FROM fleet_car fc WHERE fc.car_number IN (<car list: Vinay_current_list + Pending FTD + Calling_Log>)),
t AS (SELECT dt.car_id, MIN(dt.date) AS first_trip, SUM(dt.trips) AS total_trips,
  SUM(CASE WHEN dt.date >= DATE_TRUNC('week', CURRENT_DATE)::date - 7 AND dt.date < DATE_TRUNC('week', CURRENT_DATE)::date THEN dt.trips ELSE 0 END) AS last_week_trips,
  SUM(CASE WHEN dt.date >= DATE_TRUNC('week', CURRENT_DATE)::date THEN dt.trips ELSE 0 END) AS this_week_trips,
  MAX(dt.date) AS last_trip
 FROM fleet_dailytrip dt WHERE dt.car_id IN (SELECT car_id FROM c) AND dt.trips > 0 AND COALESCE(dt.is_deleted,0)=0 GROUP BY 1),
a AS (SELECT DISTINCT ON (s.car_number) s.car_number, s.employee_id, s.product_type, s.allocation_date::date AS alloc_date
 FROM analytics.ssot_alloc_dealloc_full s WHERE s.car_number IN (SELECT car_number FROM c)
  AND s.allocation_date::date <= CURRENT_DATE AND s.jama_date::date >= CURRENT_DATE ORDER BY s.car_number, s.allocation_datetime DESC)
SELECT c.car_number, a.employee_id AS partner_etm, a.product_type, a.alloc_date, t.first_trip, COALESCE(t.total_trips,0) AS total_trips,
 COALESCE(t.last_week_trips,0) AS last_week_trips, COALESCE(t.this_week_trips,0) AS this_week_trips, t.last_trip
FROM c LEFT JOIN t ON t.car_id=c.car_id LEFT JOIN a ON a.car_number=c.car_number
