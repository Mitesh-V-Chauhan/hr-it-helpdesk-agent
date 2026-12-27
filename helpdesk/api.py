"""Web API. Typed and spoken messages go through the same `HelpdeskAgent.ask`."""

import base64
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import tokens
from .agent import HelpdeskAgent
from .config import settings
from .guardrails import redact_pii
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


class Login(BaseModel):
    employee_id: str = Field(pattern=r"^E\d{3}$")


class Message(BaseModel):
    conversation: Conversation
    message: str = Field(max_length=5000)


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


@app.post("/api/login")
def login(body: Login) -> dict:
    """Stands in for single sign-on. Off unless DEMO_LOGIN is set."""
    if not settings.demo_login:
        raise HTTPException(404)
    return {"token": tokens.issue(body.employee_id, tokens.WEB, ttl_seconds=8 * 3600)}


@app.post("/api/chat")
async def chat(body: Message, employee: Employee, request: Request) -> dict:
    return asdict(await request.app.state.agent.ask(employee, body.conversation, body.message))


@app.post("/api/voice")
async def voice(
    audio: UploadFile,
    conversation: Annotated[Conversation, Form()],
    employee: Employee,
    request: Request,
) -> dict:
    speech: Voice = request.app.state.voice
    recording = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(recording) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too large.")
    started = time.perf_counter()
    try:
        transcript = await run_in_threadpool(speech.transcribe, recording)
    except BadAudio as error:
        raise HTTPException(422, str(error)) from error
    heard = time.perf_counter()
    reply = await request.app.state.agent.ask(employee, conversation, transcript)
    answered = time.perf_counter()
    spoken = await run_in_threadpool(speech.speak, reply.text)
    done = time.perf_counter()
    reply.trace.insert(0, {"step": "speech_to_text", "detail": "", "ms": _ms(started, heard)})
    reply.trace.append({"step": "text_to_speech", "detail": "", "ms": _ms(answered, done)})
    return {
        **asdict(reply),
        "transcript": redact_pii(transcript)[0],
        "audio": base64.b64encode(spoken).decode(),
    }


def _ms(start: float, end: float) -> int:
    return round((end - start) * 1000)
