-- Agent Daily Tracking > Daily_Raw A:X (last week + current week, pilot x 7 days). Registry row 77 -> Daily_Raw!A1.
-- agent_name = calling agent with most attempts for the pilot in that week (collections_calling_data_raw), else 'NA'.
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
),
ag AS MATERIALIZED (
    SELECT DISTINCT ON (x.week_start, x.partner_et_id) x.week_start, x.partner_et_id, x.agent_id
    FROM (
        SELECT c.week_start, c.partner_et_id, c.agent_id,
               SUM(c.attempt_count) AS att, MAX(c.last_attempt_time) AS lt
        FROM collections_calling_data_raw c, wk
        WHERE c.week_start BETWEEN wk.w0 AND wk.w1
          AND COALESCE(c.agent_id, '') <> ''
        GROUP BY 1, 2, 3
    ) x
    ORDER BY x.week_start, x.partner_et_id, x.att DESC, x.lt DESC NULLS LAST
),
dep0 AS MATERIALIZED (
    SELECT dr.employee_id,
           SUM(dr.amount) FILTER (WHERE dr.date < wk.w0) AS dp_w0,
           SUM(dr.amount) FILTER (WHERE dr.date < wk.w1) AS dp_w1
    FROM mv_deposits_raw dr, wk
    WHERE dr.deposit_type NOT IN ('OWNNOW_TO_OWNNOW', 'SD_TO_OWNNOW')
      AND dr.date < wk.w1
      AND dr.employee_id IN (SELECT partner_etm FROM m)
    GROUP BY 1
),
dep AS (
    SELECT wk.w0 AS hissab_week, employee_id, dp_w0 AS dp FROM dep0, wk
    UNION ALL
    SELECT wk.w1, employee_id, dp_w1 FROM dep0, wk
),
col AS MATERIALIZED (
    SELECT a.date::date AS dt, a.employee_id, SUM(a.amount) AS amt
    FROM mv_daily_recovery a, wk
    WHERE a.date >= wk.w0 AND a.date < wk.w1 + 7
      AND a.recovery_type IN ('razorpay_recovery', 'other_positive_recovery', 'phonepe_recovery',
                              'positive_adjustment', 'deposit_to_os')
    GROUP BY 1, 2
),
alc AS MATERIALIZED (
    SELECT DISTINCT fd.employee_id, ca.allocation_date::date AS sd,
           COALESCE(cd.date, CURRENT_DATE)::date AS ed
    FROM car_allocation ca
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    LEFT JOIN fleet_driver fd ON fd.id = ca.driver_id, wk
    WHERE ca.deactivation_date IS NULL
      AND COALESCE(cd.date, CURRENT_DATE)::date >= wk.w0
      AND fd.employee_id IN (SELECT partner_etm FROM m)
),
cl AS MATERIALIZED (
    SELECT c.date, c.partner_et_id,
           SUM(c.attempt_count) AS att, SUM(c.connect_count) AS con, SUM(c.total_call_duration) AS tt
    FROM collections_calling_data_raw c, wk
    WHERE c.date >= wk.w0 AND c.date < wk.w1 + 7
    GROUP BY 1, 2
),
g AS MATERIALIZED (
    SELECT m.*, (m.hissab_week + d.n)::date AS dt, ABS(m.total_os) AS aos
    FROM m CROSS JOIN GENERATE_SERIES(0, 6) AS d(n)
),
act AS MATERIALIZED (
    SELECT DISTINCT g.partner_etm, g.dt
    FROM g JOIN alc ON alc.employee_id = g.partner_etm AND alc.sd <= g.dt AND alc.ed >= g.dt
),
r AS (
    SELECT g.*,
           COALESCE(ph.payment_habit, 'Good') AS payment_habit,
           COALESCE(ag.agent_id, 'NA') AS agent_name,
           CASE WHEN act.dt IS NOT NULL THEN 'Active' ELSE 'Inactive' END AS active,
           COALESCE(dep.dp, 0) AS dp,
           COALESCE(SUM(col.amt) OVER w, 0) AS collected_raw,
           COALESCE(cl.att, 0) AS att, COALESCE(cl.con, 0) AS con, COALESCE(cl.tt, 0) AS tt
    FROM g
    LEFT JOIN ph  ON ph.employee_id = g.partner_etm AND ph.hissab_week = g.hissab_week
    LEFT JOIN ag  ON ag.partner_et_id = g.partner_etm AND ag.week_start = g.hissab_week
    LEFT JOIN dep ON dep.employee_id = g.partner_etm AND dep.hissab_week = g.hissab_week
    LEFT JOIN col ON col.employee_id = g.partner_etm AND col.dt = g.dt
    LEFT JOIN cl  ON cl.partner_et_id = g.partner_etm AND cl.date = g.dt
    LEFT JOIN act ON act.partner_etm = g.partner_etm AND act.dt = g.dt
    WINDOW w AS (PARTITION BY g.partner_etm, g.hissab_week ORDER BY g.dt)
),
f AS (
    SELECT r.*,
           LEAST(r.collected_raw, r.aos) AS coll100,
           r.aos - LEAST(r.collected_raw, r.aos) AS net_os,
           SUM(r.att) OVER (PARTITION BY r.partner_etm, r.hissab_week ORDER BY r.dt) AS cum_att
    FROM r
)
SELECT
    hissab_week AS week,
    dt AS date,
    city,
    product_type,
    partner_etm AS partner_et_id,
    total_os,
    payment_habit,
    CASE WHEN aos < 1000 THEN '<1K' WHEN aos < 3000 THEN '1K to <3K'
         WHEN aos <= 5000 THEN '3K to 5K' WHEN aos <= 10000 THEN '5K to 10K'
         WHEN aos <= 20000 THEN '10K to 20K' ELSE '20K+' END AS os_bucket,
    agent_name,
    active AS "active/inactive",
    dp AS week_start_dp_amount,
    CASE WHEN ABS(dp) < 1000 THEN '<1K' WHEN ABS(dp) < 5000 THEN '1K to 5K'
         WHEN ABS(dp) < 10000 THEN '5K to 10K' WHEN ABS(dp) < 15000 THEN '10K to 15K'
         WHEN ABS(dp) < 20000 THEN '15K to 20K' ELSE '20K+' END AS dp_bucket,
    collected_raw AS total_collected,
    coll100 AS total_collected_100pct,
    net_os AS net_total_os,
    CASE WHEN net_os <= 100 THEN 'Full Paid'
         WHEN aos = net_os THEN 'Not Paid' ELSE 'Partial Paid' END AS collection_status,
    cum_att AS total_attempts,
    att AS today_attempts,
    con AS today_connects,
    tt AS today_talktime,
    0 AS remarks_attempted,
    0 AS remarks_connected,
    (dt - DATE '1899-12-30')::text || partner_etm AS date_concat,
    (hissab_week - DATE '1899-12-30')::text || partner_etm AS week_concat
FROM f
ORDER BY hissab_week, dt, city, product_type, total_os, partner_etm
