"""Thin client for any OpenAI-compatible chat endpoint."""

import json
from typing import TypeVar

from openai import AsyncOpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from .config import settings

Model = TypeVar("Model", bound=BaseModel)


class LLMUnavailable(Exception):
    """The model could not be reached or gave no usable reply."""


class LLM:
    def __init__(self) -> None:
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )

    async def chat(self, messages: list[dict], **options):
        try:
            reply = await self._client.chat.completions.create(
                model=settings.llm_model, messages=messages, temperature=0, **options
            )
        except OpenAIError as error:
            raise LLMUnavailable(type(error).__name__) from error
        if not reply.choices:
            raise LLMUnavailable("empty reply")
        return reply.choices[0].message

    async def structured(self, messages: list[dict], schema: type[Model]) -> Model:
        """Ask for JSON that fits a schema, and try once more if the reply does not fit."""
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
        }
        for _ in range(2):
            message = await self.chat(messages, response_format=response_format, max_tokens=300)
            text = message.content or ""
            try:
                return schema.model_validate(json.loads(text[text.find("{") : text.rfind("}") + 1]))
            except (json.JSONDecodeError, ValidationError):
                continue
        raise LLMUnavailable("reply did not match the schema")
