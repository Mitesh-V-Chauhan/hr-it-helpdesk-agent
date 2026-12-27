import os
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import psycopg
import pytest

# Tests use their own database, port and secret, and never read the developer's .env values.
os.environ["DATABASE_NAME"] = "helpdesk_test"
os.environ["AUTH_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["DEMO_LOGIN"] = "true"
os.environ["QDRANT_URL"] = ""
_ADMIN = os.environ.get("DATABASE_ADMIN_URL", "postgresql://postgres@localhost:55432/postgres")
os.environ["DATABASE_ADMIN_URL"] = _ADMIN
_HOST = psycopg.conninfo.conninfo_to_dict(_ADMIN)
_HOSTPORT = f"{_HOST.get('host', 'localhost')}:{_HOST.get('port', 5432)}"
os.environ["MCP_DATABASE_URL"] = (
    f"postgresql://helpdesk_mcp_test:test-password@{_HOSTPORT}/helpdesk_test"
)
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    _PORT = _s.getsockname()[1]
os.environ["MCP_PORT"] = str(_PORT)
os.environ["MCP_URL"] = f"http://127.0.0.1:{_PORT}/mcp"


@pytest.fixture(scope="session")
def database():
    from helpdesk import setup_db

    setup_db.main()


@pytest.fixture(scope="session")
def mcp_server(database):
    """The real server process, so tests cross the same HTTP and SQL boundaries as production."""
    process = subprocess.Popen([sys.executable, "-m", "helpdesk.mcp_server"])
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", _PORT)) == 0:
                break
        time.sleep(0.1)
    else:
        process.kill()
        raise RuntimeError("the MCP server did not start")
    yield
    process.terminate()
    process.wait(timeout=10)


@pytest.fixture(scope="session")
def index():
    from helpdesk.retrieval import PolicyIndex

    index = PolicyIndex()
    index.build()
    return index


class ScriptedLLM:
    """Replays fixed model replies, so workflow tests are exact. evals/ uses a real model."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def _next(self, messages):
        self.prompts.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def structured(self, messages, schema):
        return schema.model_validate(self._next(messages))

    async def chat(self, messages, **options):
        reply = self._next(messages)
        if isinstance(reply, str):
            return SimpleNamespace(content=reply, tool_calls=None)
        name, arguments = reply
        call = SimpleNamespace(
            id="call-1", function=SimpleNamespace(name=name, arguments=arguments)
        )
        return SimpleNamespace(
            content=None,
            tool_calls=[call],
            model_dump=lambda exclude_none: {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    }
                ],
            },
        )


@pytest.fixture
def scripted():
    return ScriptedLLM
