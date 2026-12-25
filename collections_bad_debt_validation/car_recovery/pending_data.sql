WITH logs AS MATERIALIZED (
    SELECT sl.recovery_id,
           (ARRAY_AGG(sl.datetime ORDER BY sl.id DESC)
               FILTER (WHERE sl.recovery_status IN ('complete','failed','cancelled')))[1] AS log_close
    FROM recovery_status_logs sl
    GROUP BY 1
),
base AS MATERIALIZED (
    SELECT a.*
    FROM recovery_cars a
    LEFT JOIN logs l ON l.recovery_id = a.id
    WHERE COALESCE(a.rec_tags_id, 0) NOT IN (111,112,113)
      AND l.log_close IS NULL
),
team_pick AS MATERIALIZED (
    SELECT DISTINCT ON (a.id) a.id, fct.team_id
    FROM base a
    JOIN fleet_car_team fct ON fct.car_id = a.car_id
         AND fct.start_date <= a.activation_date
         AND fct.start_date <= COALESCE(fct.end_date, CURRENT_DATE)
    ORDER BY a.id, fct.start_date DESC
),
alloc_pick AS MATERIALIZED (
    SELECT DISTINCT ON (a.id) a.id, ca.driver_id
    FROM base a
    JOIN car_allocation ca ON ca.car_id = a.car_id
         AND ca.deactivation_date IS NULL AND ca.driver_id IS NOT NULL
         AND ca.allocation_date <= a.activation_date
    ORDER BY a.id, ca.id DESC
),
pp AS MATERIALIZED (
    SELECT a.id, COALESCE(fd.id, fd2.id) AS pid, COALESCE(fd.employee_id, fd2.employee_id) AS emp
    FROM base a
    LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
    LEFT JOIN alloc_pick al ON al.id = a.id
    LEFT JOIN fleet_driver fd2 ON fd2.id = al.driver_id
),
act AS MATERIALIZED (
    SELECT DISTINCT ca.driver_id
    FROM car_allocation ca
    WHERE ca.deactivation_date IS NULL AND ca.deallocation_id IS NULL
      AND ca.driver_id IN (SELECT pid FROM pp)
),
os_cur AS MATERIALIZED (
    SELECT DISTINCT ON (o.partner_id) o.partner_id, o.total_os
    FROM fleet_leasing_total_os o
    WHERE o.week_start_date >= DATE_TRUNC('week', CURRENT_DATE)::DATE - 56
      AND o.week_start_date <= DATE_TRUNC('week', CURRENT_DATE)::DATE
      AND (o.partner_id + 0) IN (SELECT pid FROM pp)
    ORDER BY o.partner_id, o.week_start_date DESC, o.id DESC
)
SELECT
    TO_CHAR(a.activation_date::DATE, 'YYYY-MM-DD') AS start_date,
    fcity.name AS city,
    COALESCE(bv.name, '') AS business_vertical,
    COALESCE(pm.name, '') AS payment_model,
    COALESCE(pp.emp, '') AS employee_id,
    fcar.car_number,
    COALESCE(a.recovery_status, 'pending') AS recovery_status,
    COALESCE(a.reason, '') AS recovery_reason,
    COALESCE(a.remarks, '') AS remarks,
    (CURRENT_DATE - a.activation_date::DATE) AS tat_days,
    TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') AS last_updated,
    CASE WHEN act.driver_id IS NOT NULL THEN 'Active' ELSE 'Inactive' END AS is_active,
    CASE
        WHEN CURRENT_DATE - a.activation_date::DATE <= 7  THEN '1) 0-7 Days'
        WHEN CURRENT_DATE - a.activation_date::DATE <= 15 THEN '2) 8-15 Days'
        WHEN CURRENT_DATE - a.activation_date::DATE <= 30 THEN '3) 16-30 Days'
        WHEN CURRENT_DATE - a.activation_date::DATE <= 60 THEN '4) 31-60 Days'
        ELSE '5) 60+ Days'
    END AS pending_bucket,
    ROUND(COALESCE(oc.total_os, 0), 0) AS current_os
FROM base a
LEFT JOIN fleet_car fcar ON fcar.id = a.car_id
LEFT JOIN team_pick tp ON tp.id = a.id
LEFT JOIN fleet_team ft ON ft.id = tp.team_id
LEFT JOIN fleet_city fcity ON fcity.id = ft.city_id
LEFT JOIN common_utils_business_vertical bv ON bv.id = ft.business_vertical_id
LEFT JOIN common_utils_payment_model_types pm ON pm.id = ft.payment_model_id
LEFT JOIN pp ON pp.id = a.id
LEFT JOIN act ON act.driver_id = pp.pid
LEFT JOIN os_cur oc ON oc.partner_id = pp.pid
ORDER BY a.activation_date, fcity.name
