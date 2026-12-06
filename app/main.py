"""Web server for the AI Tutor: a chat page plus a small JSON API.

Each browser gets an anonymous user ID (kept in the browser's local storage). Every user
can have several conversations ("sessions"), and every message is saved to the database
by ADK's DatabaseSessionService, so the tutor remembers the whole conversation, even
after the server restarts, and users never see each other's chats.

Run locally:   uvicorn app.main:app --reload     then open http://127.0.0.1:8000
"""
import asyncio
import logging
import os
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # read .env before the agents are created

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from google.adk.errors import StaleSessionError  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import DatabaseSessionService  # noqa: E402
from google.genai import errors as genai_errors  # noqa: E402
from google.genai import types  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from tutor import root_agent  # noqa: E402
from tutor.agents import is_timeout  # noqa: E402

log = logging.getLogger("ai-tutor")
logging.basicConfig(level=logging.INFO)

APP_NAME = "ai_tutor"
STATIC = Path(__file__).parent / "static"
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_MESSAGE_CHARS = 4000
RATE_LIMIT = int(os.getenv("MESSAGES_PER_MINUTE", "8"))  # per user, protects the free Gemini quota
REPLY_TIMEOUT = int(os.getenv("REPLY_TIMEOUT_SECONDS", "120"))  # give up on a reply after this long


def database_url() -> str:
    """Use DATABASE_URL (e.g. Supabase) if set, otherwise a local SQLite file."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return "sqlite+aiosqlite:///./tutor.db"
    # Accept the plain postgres URL Supabase shows and switch it to the async driver
    url = re.sub(r"^postgres(ql)?://", "postgresql+asyncpg://", url)
    return url


def make_session_service() -> DatabaseSessionService:
    url = database_url()
    kwargs = {"pool_pre_ping": True}
    if url.startswith("postgresql+asyncpg"):
        # Works with Supabase's session and transaction poolers alike
        kwargs["connect_args"] = {"statement_cache_size": 0}
        kwargs["pool_size"] = 3
        kwargs["max_overflow"] = 2
    return DatabaseSessionService(db_url=url, **kwargs)


session_service = make_session_service()
runner = Runner(app_name=APP_NAME, agent=root_agent, session_service=session_service)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log.info("Database: %s", database_url().split("@")[-1])  # never log the password
    yield
    await runner.close()


app = FastAPI(title="AI Tutor", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# ------------------------------------------------------------------ helpers
_recent: dict[str, deque] = defaultdict(deque)
_session_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one reply at a time per conversation


def check_rate_limit(user_id: str) -> None:
    now = time.monotonic()
    q = _recent[user_id]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        raise HTTPException(429, "You're sending messages quickly. Please wait a few seconds and try again.")
    q.append(now)


def check_id(value: str, what: str) -> str:
    if not ID_PATTERN.match(value or ""):
        raise HTTPException(400, f"Invalid {what}.")
    return value


def text_of(content: types.Content | None) -> str:
    if not content or not content.parts:
        return ""
    return "".join(p.text for p in content.parts if p.text and not getattr(p, "thought", False)).strip()


def messages_of(session) -> list[dict]:
    """The visible chat: the user's messages and the tutor's replies (tool calls are skipped)."""
    out = []
    for ev in session.events:
        text = text_of(ev.content)
        if not text:
            continue
        if ev.author == "user":
            out.append({"role": "user", "text": text})
        elif ev.author == root_agent.name:
            out.append({"role": "tutor", "text": text})
    return out


async def get_owned_session(user_id: str, session_id: str):
    session = await session_service.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
    if not session:
        raise HTTPException(404, "Conversation not found.")
    return session


# ------------------------------------------------------------------ routes
class NewSession(BaseModel):
    user_id: str


class ChatIn(BaseModel):
    user_id: str
    session_id: str
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/api/sessions")
async def list_sessions(user_id: str = Query(...)):
    check_id(user_id, "user ID")
    resp = await session_service.list_sessions(app_name=APP_NAME, user_id=user_id)
    items = [{"id": s.id, "title": (s.state or {}).get("title") or "New conversation",
              "updated": s.last_update_time} for s in resp.sessions]
    return sorted(items, key=lambda s: s["updated"] or 0, reverse=True)


@app.post("/api/sessions")
async def create_session(body: NewSession):
    check_id(body.user_id, "user ID")
    s = await session_service.create_session(app_name=APP_NAME, user_id=body.user_id, state={"title": ""})
    return {"id": s.id, "title": "New conversation"}


@app.get("/api/sessions/{session_id}")
async def get_messages(session_id: str, user_id: str = Query(...)):
    check_id(user_id, "user ID"), check_id(session_id, "conversation ID")
    session = await get_owned_session(user_id, session_id)
    return {"id": session.id, "title": (session.state or {}).get("title") or "New conversation",
            "messages": messages_of(session)}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, user_id: str = Query(...)):
    check_id(user_id, "user ID"), check_id(session_id, "conversation ID")
    await get_owned_session(user_id, session_id)
    await session_service.delete_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
    return {"ok": True}


@app.post("/api/chat")
async def chat(body: ChatIn):
    check_id(body.user_id, "user ID"), check_id(body.session_id, "conversation ID")
    message = body.message.strip()
    if not message:
        raise HTTPException(400, "Message is empty.")

    lock = _session_locks[body.session_id]
    if lock.locked():  # e.g. a double-click, or a second tab on the same conversation
        raise HTTPException(409, "I'm still answering your previous message. Please wait for it to finish.")
    check_rate_limit(body.user_id)

    async with lock:
        session = await get_owned_session(body.user_id, body.session_id)

        # Name the conversation after its first message
        state_delta = None
        if not (session.state or {}).get("title"):
            title = re.sub(r"\s+", " ", message)[:60]
            state_delta = {"title": title + ("…" if len(message) > 60 else "")}

        result = {"reply": "", "error": ""}

        async def run_tutor():
            async for event in runner.run_async(
                user_id=body.user_id, session_id=body.session_id,
                new_message=types.Content(role="user", parts=[types.Part(text=message)]),
                state_delta=state_delta,
            ):
                if event.error_code or event.error_message:
                    result["error"] = f"{event.error_code}: {event.error_message}"
                if event.author == root_agent.name and event.is_final_response():
                    result["reply"] = text_of(event.content) or result["reply"]

        started = time.monotonic()
        try:
            await asyncio.wait_for(run_tutor(), timeout=REPLY_TIMEOUT)
        except asyncio.TimeoutError:
            log.warning("Reply timed out after %ss (model %s)", REPLY_TIMEOUT, os.getenv("GEMINI_MODEL", "default"))
            raise HTTPException(504, "The tutor took too long to answer. Please try again in a moment.")
        except StaleSessionError:
            log.warning("Stale session %s (it changed while loading)", body.session_id)
            raise HTTPException(409, "This conversation was updated elsewhere. Please refresh the page and try again.")
        except genai_errors.ClientError as e:
            log.warning("Gemini client error: %s", e)
            if getattr(e, "code", None) == 429:
                raise HTTPException(429, "The free Gemini quota is busy right now. Please wait a minute and try again.")
            raise HTTPException(502, "The AI model rejected the request. Check the GOOGLE_API_KEY and GEMINI_MODEL settings.")
        except genai_errors.ServerError as e:
            log.warning("Gemini server error: %s", e)
            raise HTTPException(503, "The AI models are busy right now. Please try again in a minute.")
        except Exception as e:
            if not is_timeout(e):
                raise
            log.warning("Every model timed out: %r", e)
            raise HTTPException(504, "The AI models are very slow right now. Please try again in a minute.")
        log.info("Replied in %.1fs", time.monotonic() - started)

    if result["error"]:
        log.warning("Model returned an error event: %s", result["error"])
    reply = result["reply"] or "Sorry, I couldn't come up with an answer to that. Could you rephrase it?"
    return {"reply": reply, "title": (state_delta or {}).get("title")}


@app.exception_handler(Exception)
async def unhandled(_request, exc):
    log.exception("Unhandled error: %s", exc)
    return JSONResponse({"detail": "Something went wrong on the server. Please try again."}, status_code=500)
