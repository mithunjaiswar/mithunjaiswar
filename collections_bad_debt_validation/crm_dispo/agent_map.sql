SELECT e.id AS agent_id, COALESCE(au.username, e.name) AS username, COALESCE(fc.name, '') AS city, COALESCE(e.name, '') AS agent_name, COALESCE(e.employee_id, '') AS employee_id
FROM everest_employee e
LEFT JOIN auth_user au ON au.id = e.auth_user_id
LEFT JOIN fleet_city fc ON fc.id = e.city_id
ORDER BY e.id
