WITH lg AS MATERIALIZED (
    SELECT sl.recovery_id,
           (ARRAY_AGG(sl.datetime ORDER BY sl.id DESC) FILTER (WHERE sl.recovery_status IN ('complete','failed','cancelled')))[1] AS log_close
    FROM recovery_status_logs sl
    GROUP BY 1
),
rc AS MATERIALIZED (
    SELECT a.id, a.activation_date::DATE AS sd,
           CASE WHEN a.rec_tags_id IN (111,112,113) THEN COALESCE(l.log_close, a.updated_at AT TIME ZONE 'Asia/Kolkata')::DATE END AS cd,
           CASE WHEN a.rec_tags_id = 111 THEN 'Completed' WHEN a.rec_tags_id IN (112,113) THEN 'Cancelled' ELSE 'Pending' END AS st,
           COALESCE(fd.employee_id, fd2.employee_id) AS etm
    FROM recovery_cars a
    LEFT JOIN lg l ON l.recovery_id = a.id
    LEFT JOIN fleet_driver fd ON fd.id = a.driver_id
    LEFT JOIN LATERAL (
        SELECT ca.driver_id FROM car_allocation ca
        WHERE ca.car_id = a.car_id AND ca.deactivation_date IS NULL AND ca.driver_id IS NOT NULL
          AND ca.allocation_date <= a.activation_date AND a.driver_id IS NULL
        ORDER BY ca.id DESC LIMIT 1
    ) al ON TRUE
    LEFT JOIN fleet_driver fd2 ON fd2.id = al.driver_id
    WHERE a.activation_date >= DATE '2026-06-01'
       OR a.rec_tags_id IS NULL OR a.rec_tags_id NOT IN (111,112,113)
),
os AS MATERIALIZED (
    SELECT x.hissab_week AS wk, x.partner_etm AS etm, x.city,
           CASE WHEN x.product_type = 'EV' AND x.revenue_type = 'D2O' AND x.eip_tag = 1 THEN 'EV'
                WHEN x.product_type = 'EV' AND x.revenue_type = 'D2O' THEN 'EV_D2O' ELSE x.product_type END AS prod,
           COALESCE(x.total_os, 0) AS total_os, COALESCE(x.active_inactive_flag, '') AS act
    FROM analytics.collections_bad_debt_mv x
    WHERE x.for_collections = 1 AND x.hissab_week >= DATE '2026-09-21'
),
pw AS MATERIALIZED (
    SELECT o.wk, o.etm, o.city, o.prod, o.total_os, o.act,
           MAX(CASE WHEN r.st = 'Pending' OR r.cd IS NULL OR r.cd > o.wk + 6 THEN 1 ELSE 0 END) FILTER (WHERE r.id IS NOT NULL) AS pend_in_wk,
           COUNT(r.id) AS rec_cases,
           MAX(LEAST(o.wk + 6, COALESCE(r.cd, CURRENT_DATE), CURRENT_DATE) - r.sd) AS max_pending_days
    FROM os o
    LEFT JOIN rc r ON r.etm = o.etm AND r.sd <= o.wk + 6 AND (r.cd IS NULL OR r.cd >= o.wk)
    GROUP BY 1, 2, 3, 4, 5, 6
)
SELECT TO_CHAR(wk, 'YYYY-MM-DD') AS hissab_week, city, prod AS product_type,
       COUNT(*) AS os_partners,
       COUNT(*) FILTER (WHERE act = 'Active') AS os_partners_active,
       ROUND(SUM(total_os)) AS total_os,
       COUNT(*) FILTER (WHERE rec_cases > 0) AS in_car_recovery,
       COUNT(*) FILTER (WHERE pend_in_wk = 1) AS recovery_pending_in_week,
       ROUND(SUM(total_os) FILTER (WHERE rec_cases > 0)) AS os_in_car_recovery,
       COUNT(*) FILTER (WHERE rec_cases > 0 AND max_pending_days <= 7) AS pending_0_7,
       COUNT(*) FILTER (WHERE rec_cases > 0 AND max_pending_days BETWEEN 8 AND 15) AS pending_8_15,
       COUNT(*) FILTER (WHERE rec_cases > 0 AND max_pending_days BETWEEN 16 AND 30) AS pending_16_30,
       COUNT(*) FILTER (WHERE rec_cases > 0 AND max_pending_days > 30) AS pending_30_plus,
       TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI:SS') AS last_updated
FROM pw
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
