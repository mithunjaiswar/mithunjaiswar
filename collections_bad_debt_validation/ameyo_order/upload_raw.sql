SELECT c.id AS collection_call_id, fc.name AS city, c.driver_id, fd.employee_id AS et_id,
 COALESCE(ag.name, 'No agent') AS agent, c.status AS crm_status,
 TO_CHAR(c.pushed_at, 'YYYY-MM-DD HH24:MI:SS') AS pushed_at
FROM collection_call c
LEFT JOIN fleet_city fc ON fc.id = c.city_id
LEFT JOIN fleet_driver fd ON fd.id = c.driver_id
LEFT JOIN everest_employee ag ON ag.id = c.agent_id
WHERE c.call_date = CURRENT_DATE AND c.channel = 'tc' AND c.is_deleted = 0
ORDER BY fc.name, c.pushed_at NULLS LAST, c.id
