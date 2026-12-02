-- Collections: Agent Daily Tracking > Daily_Raw A:G (last week + current week, pilot x 7 days).
-- Replaces the Monday manual paste from India Collections Dashboard Raw_Data.
-- product_type = Raw_Data product_type logic; total_os = negative_os (MV total_os);
-- payment_habit = driver_repayment_habit latest row with week_start_date <= week, else 'Good'.
WITH wk AS (
    SELECT (DATE_TRUNC('week', CURRENT_DATE) - INTERVAL '7 days')::date AS w0,
           DATE_TRUNC('week', CURRENT_DATE)::date AS w1
),
m AS MATERIALIZED (
    SELECT m.hissab_week, m.city, m.partner_etm, COALESCE(m.total_os, 0) AS total_os,
           CASE WHEN m.product_type = 'EV' AND m.revenue_type = 'D2O' AND m.eip_tag = 1 THEN 'EV'
                WHEN m.product_type = 'EV' AND m.revenue_type = 'D2O' THEN 'EV_D2O'
                ELSE m.product_type END AS product_type
    FROM analytics.collections_bad_debt_mv m, wk
    WHERE m.for_collections = 1
      AND m.hissab_week BETWEEN wk.w0 AND wk.w1
),
ph AS MATERIALIZED (
    SELECT DISTINCT ON (fd.employee_id, w.hissab_week)
           fd.employee_id, w.hissab_week, a.payment_habit
    FROM (SELECT DISTINCT hissab_week FROM m) w
    JOIN driver_repayment_habit a ON a.week_start_date <= w.hissab_week
                                 AND a.week_start_date >= w.hissab_week - 56
    JOIN fleet_driver fd ON fd.id = a.driver_id
    WHERE fd.employee_id IN (SELECT partner_etm FROM m)
    ORDER BY fd.employee_id, w.hissab_week, a.week_start_date DESC, a.id DESC
)
SELECT
    m.hissab_week AS week,
    (m.hissab_week + d.n)::date AS date,
    m.city,
    m.product_type,
    m.partner_etm AS partner_et_id,
    m.total_os,
    COALESCE(ph.payment_habit, 'Good') AS payment_habit
FROM m
CROSS JOIN GENERATE_SERIES(0, 6) AS d(n)
LEFT JOIN ph ON ph.employee_id = m.partner_etm AND ph.hissab_week = m.hissab_week
ORDER BY m.hissab_week, d.n, m.city, m.product_type, m.total_os
