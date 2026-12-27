-- {role} is the user in MCP_DATABASE_URL. setup_db.py fills it in.
GRANT USAGE ON SCHEMA public TO {role};
GRANT SELECT (id, full_name, department, job_title, location, status, joined_on, manager_id, work_email)
    ON employees TO {role};
GRANT SELECT ON leave_balances, leave_requests, assets, tickets TO {role};
GRANT INSERT (employee_id, category, priority, summary, request_key) ON tickets TO {role};
