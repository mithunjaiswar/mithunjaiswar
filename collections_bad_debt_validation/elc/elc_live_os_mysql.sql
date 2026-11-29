-- =====================================================================================
-- ELC pilots in live OS - Superset SQL Lab, database "everestfleet-prod-db" (MySQL 8). No mv_* tables.
-- Population : pilots in hissab_driver_live_os on the as-of day (is_active = 1)
--              as-of day = today if today's live OS is loaded for > 5000 pilots, else yesterday
-- Tenure     : days with a car = car_allocation.allocation_date -> car_deallocation.date (open allocation -> as-of day)
--              overlapping allocations (2 cars at once / same-day re-allocation) counted once
-- ELC        : tenure < 30 days, else Non_ELC
-- =====================================================================================
WITH asof AS (
    SELECT CASE WHEN (SELECT COUNT(*) FROM hissab_driver_live_os h
                      WHERE h.date = CURRENT_DATE AND h.is_active = 1) > 5000
                THEN CURRENT_DATE ELSE CURRENT_DATE - INTERVAL 1 DAY END AS d
),
los AS (   -- live OS pilots on the as-of day
    SELECT h.driver_id, MAX(h.live_os) AS live_os
    FROM hissab_driver_live_os h
    WHERE h.is_active = 1 AND h.date = (SELECT d FROM asof)
    GROUP BY h.driver_id
),
iv AS (   -- every car stint of these pilots, cut at the as-of day
    SELECT ca.driver_id, ca.car_id,
           DATE(ca.allocation_date) AS s,
           LEAST(COALESCE(DATE(cd.date), (SELECT d FROM asof)), (SELECT d FROM asof)) AS e,
           (ca.deallocation_id IS NULL) AS is_open
    FROM car_allocation ca
    JOIN los l ON l.driver_id = ca.driver_id
    LEFT JOIN car_deallocation cd ON cd.id = ca.deallocation_id
    WHERE ca.deactivation_date IS NULL
      AND DATE(ca.allocation_date) <= (SELECT d FROM asof)
),
iv2 AS (
    SELECT iv.*,
           MAX(e) OVER (PARTITION BY driver_id ORDER BY s, e
                        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prev_end
    FROM iv
    WHERE e >= s
),
iv3 AS (   -- island id: a new island starts when the stint begins after every earlier stint ended
    SELECT iv2.*,
           SUM(CASE WHEN prev_end IS NULL OR s > prev_end THEN 1 ELSE 0 END)
               OVER (PARTITION BY driver_id ORDER BY s, e ROWS UNBOUNDED PRECEDING) AS island
    FROM iv2
),
isl AS (
    SELECT driver_id, island, MIN(s) AS s, MAX(e) AS e FROM iv3 GROUP BY driver_id, island
),
ten AS (
    SELECT i.driver_id,
           SUM(DATEDIFF(i.e, i.s) + 1) AS tenure_days,
           MIN(i.s) AS first_allocation_date,
           MAX(i.s) AS latest_stint_start,
           COUNT(*) AS stints
    FROM isl i
    GROUP BY i.driver_id
),
cur AS (   -- car on the pilot now
    SELECT iv.driver_id,
           COUNT(DISTINCT iv.car_id) AS active_cars,
           GROUP_CONCAT(DISTINCT fc.car_number ORDER BY fc.car_number SEPARATOR ', ') AS car_numbers
    FROM iv
    LEFT JOIN fleet_car fc ON fc.id = iv.car_id
    WHERE iv.is_open = 1
    GROUP BY iv.driver_id
),
cty AS (   -- city from the latest active deposit plan
    SELECT driver_id, city_id FROM (
        SELECT dp.driver_id, dp.city_id,
               ROW_NUMBER() OVER (PARTITION BY dp.driver_id ORDER BY dp.activation_date DESC, dp.id DESC) AS rn
        FROM deposit_plan dp
        JOIN los l ON l.driver_id = dp.driver_id
        WHERE dp.deactivation_date IS NULL
    ) x WHERE rn = 1
)
SELECT
    (SELECT d FROM asof)                    AS `As Of Date`,
    fd.employee_id                          AS `Employee ID`,
    fd.name                                 AS `Pilot Name`,
    fc2.name                                AS `City`,
    t.first_allocation_date                 AS `First Allocation Date`,
    t.latest_stint_start                    AS `Latest Stint Start`,
    t.stints                                AS `Stints`,
    t.tenure_days                           AS `Tenure Days`,
    CASE WHEN t.tenure_days IS NULL THEN 'Unknown'
         WHEN t.tenure_days < 30 THEN 'ELC' ELSE 'Non_ELC' END AS `ELC / Non ELC`,
    CASE WHEN c.driver_id IS NULL THEN 'Inactive' ELSE 'Active' END AS `Car Status`,
    c.car_numbers                           AS `Car Numbers`,
    ROUND(l.live_os)                        AS `Live OS`,
    ROUND(GREATEST(-l.live_os, 0))          AS `Owed`
FROM los l
JOIN fleet_driver fd ON fd.id = l.driver_id
LEFT JOIN ten t ON t.driver_id = l.driver_id
LEFT JOIN cur c ON c.driver_id = l.driver_id
LEFT JOIN cty ct ON ct.driver_id = l.driver_id
LEFT JOIN fleet_city fc2 ON fc2.id = ct.city_id
ORDER BY (t.tenure_days < 30) DESC, `City`, t.tenure_days;
