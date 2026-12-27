"""Signed tokens carry the caller's identity. The language model never sees or sets it."""

import time

import jwt

from .config import settings

WEB, MCP = "helpdesk-web", "helpdesk-mcp"


def issue(employee_id: str, audience: str, ttl_seconds: int) -> str:
    claims = {"sub": employee_id, "aud": audience, "exp": int(time.time()) + ttl_seconds}
    return jwt.encode(claims, settings.auth_secret, algorithm="HS256")


def verify(token: str, audience: str) -> str | None:
    """Return the employee ID, or None if the token is invalid, expired or for another service."""
    try:
        claims = jwt.decode(
            token,
            settings.auth_secret,
            algorithms=["HS256"],
            audience=audience,
            options={"require": ["sub", "aud", "exp"]},
        )
    except jwt.InvalidTokenError:
        return None
    return claims["sub"]
