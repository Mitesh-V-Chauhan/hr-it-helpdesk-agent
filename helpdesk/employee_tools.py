"""MCP client. Opens a short connection per request, signed as the current employee."""

import json
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from . import tokens
from .config import settings


class ToolsUnavailable(Exception):
    """The MCP server could not be reached."""


@asynccontextmanager
async def _connect(employee_id: str):
    token = tokens.issue(employee_id, tokens.MCP, ttl_seconds=60)
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=10) as http:
        async with Client(streamable_http_client(settings.mcp_url, http_client=http)) as client:
            yield client


async def list_tools(employee_id: str) -> list[dict]:
    """The server's tools in the format chat models expect."""
    try:
        async with _connect(employee_id) as client:
            tools = (await client.list_tools()).tools
    except Exception as error:  # the SDK raises transport errors inside exception groups
        raise ToolsUnavailable from error
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            },
        }
        for tool in tools
    ]


async def call_tool(employee_id: str, name: str, arguments: dict) -> tuple[bool, str]:
    """Return (succeeded, text). A refusal is an ordinary result, not an exception."""
    try:
        async with _connect(employee_id) as client:
            result = await client.call_tool(name, arguments)
    except Exception as error:
        raise ToolsUnavailable from error
    if result.is_error:
        text = result.content[0].text if result.content else ""
        return False, text.removeprefix(f"Error executing tool {name}: ")
    return True, json.dumps(result.structured_content)
