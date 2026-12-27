"""Authorization and tool behavior through the real MCP server and Postgres."""

import asyncio
import json

import psycopg
import pytest

from helpdesk import tokens
from helpdesk.config import settings
from helpdesk.employee_tools import ToolsUnavailable, call_tool, list_tools

pytestmark = pytest.mark.usefixtures("mcp_server")


def call(caller, name, **arguments):
    ok, text = asyncio.run(call_tool(caller, name, arguments))
    return ok, json.loads(text) if ok else text


def annual_days_left(result):
    return next(b["remaining_days"] for b in result["balances"] if b["leave_type"] == "annual")


@pytest.mark.parametrize("caller", ["E102", "E101", "E100"], ids=["self", "manager", "hr"])
def test_leave_balance_for_people_with_access(caller):
    ok, result = call(caller, "get_leave_balance", employee_id="E102")
    assert ok
    assert annual_days_left(result) == 13


PERSONAL_TOOLS = [
    "get_leave_balance",
    "get_employee_profile",
    "get_leave_requests",
    "get_assigned_assets",
]


@pytest.mark.parametrize("tool", PERSONAL_TOOLS)
@pytest.mark.parametrize("caller", ["E104", "E103", "E105"], ids=["other", "teammate", "director"])
def test_no_access_to_other_people(caller, tool):
    ok, text = call(caller, tool, employee_id="E102")
    assert not ok
    assert text == "No record is available to you for E102."


def test_report_cannot_see_their_manager():
    assert not call("E102", "get_employee_profile", employee_id="E101")[0]


def test_unknown_and_forbidden_ids_look_the_same():
    _, forbidden = call("E102", "get_leave_balance", employee_id="E104")
    _, unknown = call("E102", "get_leave_balance", employee_id="E999")
    assert forbidden.replace("E104", "X") == unknown.replace("E999", "X")


@pytest.mark.parametrize("bad", ["E102' OR '1'='1", "e102", "", "E1021", "*"])
def test_malformed_ids_are_rejected(bad):
    assert not call("E100", "get_leave_balance", employee_id=bad)[0]


def test_tickets_are_private_even_from_hr():
    owner = call("E102", "list_my_tickets")[1]["tickets"]
    hr = call("E100", "list_my_tickets")[1]["tickets"]
    assert owner
    assert hr == []


def test_repeated_request_key_creates_one_ticket():
    draft = {"category": "IT", "priority": "low", "summary": "Need a new mouse"}
    before = len(call("E103", "list_my_tickets")[1]["tickets"])
    first = call("E103", "create_ticket", **draft, request_key="same-key-1")[1]
    again = call("E103", "create_ticket", **draft, request_key="same-key-1")[1]
    assert first == again
    assert len(call("E103", "list_my_tickets")[1]["tickets"]) == before + 1


def test_same_request_key_from_two_people_makes_two_tickets():
    draft = {"category": "HR", "priority": "low", "summary": "Payslip question"}
    one = call("E104", "create_ticket", **draft, request_key="shared-key")[1]
    two = call("E105", "create_ticket", **draft, request_key="shared-key")[1]
    assert one["ticket_id"] != two["ticket_id"]


@pytest.mark.parametrize(
    "change", [{"priority": "urgent"}, {"category": "Legal"}, {"summary": "x" * 301}]
)
def test_invalid_tickets_are_rejected(change):
    draft = {"category": "IT", "priority": "low", "summary": "Need a mouse", **change}
    assert not call("E103", "create_ticket", **draft, request_key="invalid-key")[0]


@pytest.mark.parametrize(
    "token",
    [
        tokens.issue("E100", tokens.WEB, 60),
        tokens.issue("E100", tokens.MCP, -1),
        tokens.issue("E100", tokens.MCP, 60)[:-4] + "AAAA",
        "",
    ],
    ids=["wrong audience", "expired", "bad signature", "missing"],
)
def test_bad_tokens_are_refused(token, monkeypatch):
    monkeypatch.setattr(tokens, "issue", lambda *args, **kwargs: token)
    with pytest.raises(ToolsUnavailable):
        asyncio.run(list_tools("E100"))


def test_database_role_cannot_read_sensitive_columns_or_skip_row_security():
    with psycopg.connect(settings.mcp_database_url, autocommit=True) as db:
        for column in ("phone", "pan", "monthly_salary_inr"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(f"SELECT {column} FROM employees")
        # With no caller set, nothing is visible.
        assert db.execute("SELECT count(*) FROM employees").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("UPDATE leave_balances SET used = 0")


def test_no_tool_mentions_sensitive_fields():
    text = json.dumps(asyncio.run(list_tools("E100"))).lower()
    assert not any(word in text for word in ("salary", "pan", "phone number"))
