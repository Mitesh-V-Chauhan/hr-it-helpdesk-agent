"""Web API. A spoken question becomes text first, so every question goes through /api/chat."""

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import tokens
from .agent import HelpdeskAgent
from .config import settings
from .voice import BadAudio, Voice

STATIC = Path(__file__).parent / "static"
MAX_AUDIO_BYTES = 10_000_000


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.agent = await run_in_threadpool(HelpdeskAgent)
    app.state.voice = await run_in_threadpool(Voice)
    yield


app = FastAPI(title="HR and IT helpdesk agent", lifespan=lifespan)

Conversation = Annotated[str, Field(pattern=r"^[\w-]{8,64}$")]


class Person(BaseModel):
    id: str
    name: str
    note: str = ""


class Page(BaseModel):
    name: str
    examples: list[str]
    people: list[Person]


class Login(BaseModel):
    employee_id: str = Field(pattern=r"^E\d{3}$")


class Message(BaseModel):
    conversation: Conversation
    message: str = Field(max_length=5000)


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def current_employee(authorization: Annotated[str, Header()] = "") -> str:
    employee_id = tokens.verify(authorization.removeprefix("Bearer "), tokens.WEB)
    if employee_id is None:
        raise HTTPException(401, "Please sign in again.")
    return employee_id


Employee = Annotated[str, Depends(current_employee)]


@app.get("/")
def page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/page")
def page_settings() -> Page:
    """What the page shows, read on each load so an edit needs no restart."""
    page = Page(**yaml.safe_load(settings.page_file.read_text(encoding="utf-8")))
    return page if settings.demo_login else page.model_copy(update={"people": []})


@app.post("/api/login")
def login(body: Login) -> dict:
    """Stands in for single sign-on. Off unless DEMO_LOGIN is set."""
    if not settings.demo_login:
        raise HTTPException(404)
    return {"token": tokens.issue(body.employee_id, tokens.WEB, ttl_seconds=8 * 3600)}


@app.post("/api/chat")
async def chat(body: Message, employee: Employee, request: Request) -> dict:
    return asdict(await request.app.state.agent.ask(employee, body.conversation, body.message))


@app.post("/api/chat/stream")
async def chat_stream(body: Message, employee: Employee, request: Request) -> StreamingResponse:
    """The same as /api/chat, but first sends the name of each step as it starts.

    The answer comes whole, because it is checked against its sources before anyone sees it.
    """
    events: asyncio.Queue[dict | None] = asyncio.Queue()

    async def work() -> None:
        try:
            reply = await request.app.state.agent.ask(
                employee,
                body.conversation,
                body.message,
                on_step=lambda step: events.put_nowait({"step": step}),
            )
            events.put_nowait({"reply": asdict(reply)})
        finally:
            events.put_nowait(None)

    async def lines():
        task = asyncio.create_task(work())
        while (event := await events.get()) is not None:
            yield json.dumps(event) + "\n"
        await task

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.post("/api/transcribe")
async def transcribe(audio: UploadFile, employee: Employee, request: Request) -> dict:
    """Turn speech into text for the employee to check. Nothing is asked until they send it."""
    recording = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(recording) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too large.")
    try:
        text = await run_in_threadpool(request.app.state.voice.transcribe, recording)
    except BadAudio as error:
        raise HTTPException(422, str(error)) from error
    return {"text": text}


@app.post("/api/speak")
async def speak(body: Speech, employee: Employee, request: Request) -> Response:
    """Read a reply aloud. It is a separate call, so the written answer never waits for it."""
    sound = await run_in_threadpool(request.app.state.voice.speak, body.text)
    return Response(sound, media_type="audio/wav")
