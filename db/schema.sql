-- Two layers protect employee data: column grants and row-level security.
-- The MCP server's role owns nothing and cannot bypass either. Its grants are in grants.sql.
CREATE TABLE employees (
    id          text PRIMARY KEY CHECK (id ~ '^E[0-9]{3}$'),
    full_name   text NOT NULL,
    department  text NOT NULL,
    job_title   text NOT NULL,
    location    text NOT NULL,
    status      text NOT NULL CHECK (status IN ('probation', 'confirmed')),
    joined_on   date NOT NULL,
    manager_id  text REFERENCES employees (id),
    role        text NOT NULL DEFAULT 'employee' CHECK (role IN ('employee', 'hr')),
    work_email  text NOT NULL UNIQUE,
    -- Sensitive columns. The MCP server's role has no permission to read them.
    phone       text NOT NULL,
    pan         text NOT NULL,
    monthly_salary_inr integer NOT NULL
);

CREATE TABLE leave_balances (
    employee_id text REFERENCES employees (id),
    year        integer NOT NULL,
    leave_type  text NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual')),
    entitled    numeric(4, 1) NOT NULL,
    used        numeric(4, 1) NOT NULL DEFAULT 0,
    PRIMARY KEY (employee_id, year, leave_type),
    CHECK (used BETWEEN 0 AND entitled)
);

CREATE TABLE leave_requests (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id text NOT NULL REFERENCES employees (id),
    leave_type  text NOT NULL,
    starts_on   date NOT NULL,
    ends_on     date NOT NULL CHECK (ends_on >= starts_on),
    status      text NOT NULL CHECK (status IN ('pending', 'approved', 'rejected'))
);

CREATE TABLE assets (
    tag         text PRIMARY KEY,
    employee_id text NOT NULL REFERENCES employees (id),
    kind        text NOT NULL,
    model       text NOT NULL,
    issued_on   date NOT NULL
);

CREATE TABLE tickets (
    id          integer GENERATED ALWAYS AS IDENTITY (START WITH 1001) PRIMARY KEY,
    employee_id text NOT NULL REFERENCES employees (id),
    category    text NOT NULL CHECK (category IN ('IT', 'HR')),
    priority    text NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    summary     text NOT NULL CHECK (length(summary) BETWEEN 5 AND 300),
    status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved')),
    request_key text NOT NULL UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- The caller is set per transaction by the MCP server from a verified token.
CREATE FUNCTION caller_id() RETURNS text LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('app.employee_id', true), '') $$;

-- SECURITY DEFINER lets the check read employees without the policy calling itself.
CREATE FUNCTION can_view(target text) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
    AS $$
        SELECT EXISTS (
            SELECT 1 FROM employees caller
            WHERE caller.id = caller_id()
              AND (caller.id = target
                   OR caller.role = 'hr'
                   OR EXISTS (SELECT 1 FROM employees e
                              WHERE e.id = target AND e.manager_id = caller.id))
        )
    $$;

ALTER TABLE employees ENABLE ROW LEVEL SECURITY;
ALTER TABLE leave_balances ENABLE ROW LEVEL SECURITY;
ALTER TABLE leave_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE tickets ENABLE ROW LEVEL SECURITY;

CREATE POLICY view_employees ON employees FOR SELECT USING (can_view(id));
CREATE POLICY view_balances ON leave_balances FOR SELECT USING (can_view(employee_id));
CREATE POLICY view_requests ON leave_requests FOR SELECT USING (can_view(employee_id));
CREATE POLICY view_assets ON assets FOR SELECT USING (can_view(employee_id));
-- Tickets are private to the person who raised them, even from HR.
CREATE POLICY view_own_tickets ON tickets FOR SELECT USING (employee_id = caller_id());
CREATE POLICY create_own_tickets ON tickets FOR INSERT WITH CHECK (employee_id = caller_id());
