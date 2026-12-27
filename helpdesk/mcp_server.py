"""MCP server for employee data and tickets.

Every request needs a signed token. The server passes the token's employee ID to Postgres,
where row-level security decides which rows exist for that person.
"""

from datetime import date
from typing import Annotated, Literal

import psycopg
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from . import tokens
from .config import settings

EmployeeId = Annotated[str, Field(pattern=r"^E\d{3}$", description="Employee ID such as E102")]
# The same words for "does not exist" and "not allowed", so nobody can probe for valid IDs.
NO_ACCESS = "No record is available to you for {}."


class Leave(BaseModel):
    leave_type: str
    entitled_days: float
    used_days: float
    remaining_days: float


class LeaveBalance(BaseModel):
    employee_id: str
    full_name: str
    year: int
    balances: list[Leave]


class Profile(BaseModel):
    employee_id: str
    full_name: str
    department: str
    job_title: str
    location: str
    status: str
    joined_on: date
    manager_id: str | None


class LeaveRequest(BaseModel):
    leave_type: str
    starts_on: date
    ends_on: date
    status: str


class LeaveRequests(BaseModel):
    employee_id: str
    requests: list[LeaveRequest]


class Asset(BaseModel):
    tag: str
    kind: str
    model: str
    issued_on: date


class Assets(BaseModel):
    employee_id: str
    assets: list[Asset]


class Ticket(BaseModel):
    ticket_id: str
    category: str
    priority: str
    summary: str
    status: str


class Tickets(BaseModel):
    tickets: list[Ticket]


class TokenVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        employee_id = tokens.verify(token, tokens.MCP)
        if employee_id is None:
            return None
        return AccessToken(token=token, client_id="helpdesk", scopes=[], subject=employee_id)


server = MCPServer(
    "helpdesk",
    token_verifier=TokenVerifier(),
    auth=AuthSettings(
        issuer_url="http://localhost",
        resource_server_url=settings.mcp_url,
        # The audience claim is already checked in tokens.verify.
        validate_token_resource=False,
    ),
    log_level="WARNING",
)


def query(statement: str, params: dict) -> list[dict]:
    """Run one statement as the authenticated caller."""
    token = get_access_token()
    if token is None or token.subject is None:
        raise ToolError("Not signed in.")
    try:
        with psycopg.connect(
            settings.mcp_database_url, row_factory=dict_row, connect_timeout=5
        ) as db:
            db.execute("SELECT set_config('app.employee_id', %s, true)", [token.subject])
            return db.execute(statement, {**params, "caller": token.subject}).fetchall()
    except psycopg.Error as error:
        # Database details stay in the server log.
        print(f"database error: {type(error).__name__}: {error}", flush=True)
        raise ToolError("The employee database is unavailable right now.") from error


def visible_employee(employee_id: str) -> dict:
    rows = query(
        """SELECT id AS employee_id, full_name, department, job_title, location, status,
                  joined_on, manager_id
           FROM employees WHERE id = %(id)s""",
        {"id": employee_id},
    )
    if not rows:
        raise ToolError(NO_ACCESS.format(employee_id))
    return rows[0]


@server.tool()
def get_leave_balance(employee_id: EmployeeId) -> LeaveBalance:
    """Annual, sick and casual leave: days entitled, used and remaining this year."""
    employee = visible_employee(employee_id)
    year = date.today().year
    rows = query(
        """SELECT leave_type, entitled AS entitled_days, used AS used_days,
                  entitled - used AS remaining_days
           FROM leave_balances WHERE employee_id = %(id)s AND year = %(year)s
           ORDER BY leave_type""",
        {"id": employee_id, "year": year},
    )
    return LeaveBalance(
        employee_id=employee_id, full_name=employee["full_name"], year=year, balances=rows
    )


@server.tool()
def get_employee_profile(employee_id: EmployeeId) -> Profile:
    """Name, department, job title, location, probation status, joining date and manager."""
    return Profile(**visible_employee(employee_id))


@server.tool()
def get_leave_requests(employee_id: EmployeeId) -> LeaveRequests:
    """Leave requests with their dates and whether they are pending, approved or rejected."""
    visible_employee(employee_id)
    rows = query(
        """SELECT leave_type, starts_on, ends_on, status FROM leave_requests
           WHERE employee_id = %(id)s ORDER BY starts_on DESC LIMIT 20""",
        {"id": employee_id},
    )
    return LeaveRequests(employee_id=employee_id, requests=rows)


@server.tool()
def get_assigned_assets(employee_id: EmployeeId) -> Assets:
    """Laptops, monitors and phones issued to an employee."""
    visible_employee(employee_id)
    rows = query(
        """SELECT tag, kind, model, issued_on FROM assets
           WHERE employee_id = %(id)s ORDER BY issued_on""",
        {"id": employee_id},
    )
    return Assets(employee_id=employee_id, assets=rows)


TICKET_COLUMNS = "'T-' || id AS ticket_id, category, priority, summary, status"


@server.tool()
def list_my_tickets() -> Tickets:
    """The caller's own helpdesk tickets and their status."""
    rows = query(f"SELECT {TICKET_COLUMNS} FROM tickets ORDER BY id DESC LIMIT 20", {})
    return Tickets(tickets=rows)


@server.tool()
def create_ticket(
    category: Literal["IT", "HR"],
    priority: Literal["low", "medium", "high", "critical"],
    summary: Annotated[str, Field(min_length=5, max_length=300)],
    request_key: Annotated[str, Field(min_length=8, max_length=64)],
) -> Ticket:
    """Create a helpdesk ticket for the caller. Repeating a request_key returns the same ticket."""
    params = {
        "category": category,
        "priority": priority,
        "summary": summary,
        "key": request_key,
    }
    query(
        """INSERT INTO tickets (employee_id, category, priority, summary, request_key)
           VALUES (%(caller)s, %(category)s, %(priority)s, %(summary)s,
                   %(caller)s || ':' || %(key)s)
           ON CONFLICT (request_key) DO NOTHING RETURNING id""",
        params,
    )
    rows = query(
        f"SELECT {TICKET_COLUMNS} FROM tickets WHERE request_key = %(caller)s || ':' || %(key)s",
        params,
    )
    return Ticket(**rows[0])


if __name__ == "__main__":
    server.run(
        transport="streamable-http",
        host=settings.mcp_host,
        port=settings.mcp_port,
        stateless_http=True,
        json_response=True,
    )
