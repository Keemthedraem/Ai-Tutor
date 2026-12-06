"""End-to-end tests of the chat API against a fake Gemini server and a temporary SQLite database.

Run:  pip install pytest httpx  &&  pytest -q
"""
import importlib
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import fake_gemini  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    server = fake_gemini.start()
    os.environ.update({
        "GOOGLE_API_KEY": "test-key",
        "GEMINI_BASE_URL": f"http://127.0.0.1:{server.server_port}",
        "DATABASE_URL": "",
        "MESSAGES_PER_MINUTE": "100",
        # The fake server makes the first three models slow, overloaded and missing,
        # so replies only work if the tutor falls back to "gemini-ok"
        "GEMINI_MODEL": "gemini-slow",
        "GEMINI_FALLBACK_MODELS": "gemini-busy,gemini-missing,gemini-ok",
        "MODEL_CALL_TIMEOUT_SECONDS": "1",
    })
    os.chdir(tmp_path_factory.mktemp("db"))  # SQLite file lands in a temp folder
    for mod in ["tutor.agents", "tutor", "app.main"]:
        sys.modules.pop(mod, None)
    main = importlib.import_module("app.main")
    from fastapi.testclient import TestClient
    with TestClient(main.app) as c:
        yield c
    server.shutdown()


def new_session(client, user):
    r = client.post("/api/sessions", json={"user_id": user})
    assert r.status_code == 200
    return r.json()["id"]


def say(client, user, session, text):
    r = client.post("/api/chat", json={"user_id": user, "session_id": session, "message": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_page_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/healthz").json() == {"ok": True}


def test_falls_back_when_models_are_slow_busy_or_missing(client):
    import time
    s = new_session(client, "user_fallbk1")
    assert say(client, "user_fallbk1", s, "hello")["reply"].startswith("FAKE TUTOR")
    started = time.monotonic()  # failed models are now skipped, so the next reply is quick
    assert say(client, "user_fallbk1", s, "hello again")["reply"].startswith("FAKE TUTOR")
    assert time.monotonic() - started < 1


def test_remembers_the_conversation(client):
    s = new_session(client, "user_alpha_1")
    first = say(client, "user_alpha_1", s, "I want to learn fractions")
    assert first["title"] == "I want to learn fractions"
    second = say(client, "user_alpha_1", s, "what is a denominator?")
    assert "sees 2 user message(s)" in second["reply"]  # earlier turn was sent back to the model
    history = client.get(f"/api/sessions/{s}", params={"user_id": "user_alpha_1"}).json()["messages"]
    assert [m["role"] for m in history] == ["user", "tutor", "user", "tutor"]


def test_users_are_isolated(client):
    a = new_session(client, "user_alpha_2")
    b = new_session(client, "user_bravo_2")
    say(client, "user_alpha_2", a, "hello from alpha")
    reply = say(client, "user_bravo_2", b, "hello from bravo")["reply"]
    assert "sees 1 user message(s)" in reply  # bravo doesn't see alpha's messages
    assert client.get(f"/api/sessions/{a}", params={"user_id": "user_bravo_2"}).status_code == 404
    titles = [s["title"] for s in client.get("/api/sessions", params={"user_id": "user_bravo_2"}).json()]
    assert titles == ["hello from bravo"]


def test_quiz_and_notes_helpers(client):
    s = new_session(client, "user_charlie3")
    assert "quiz_master" in say(client, "user_charlie3", s, "quiz me please")["reply"]
    assert "study_notes" in say(client, "user_charlie3", s, "make study notes")["reply"]


def test_rejects_bad_input(client):
    assert client.get("/api/sessions", params={"user_id": "x"}).status_code == 400
    s = new_session(client, "user_delta_44")
    r = client.post("/api/chat", json={"user_id": "user_delta_44", "session_id": s, "message": "x" * 5000})
    assert r.status_code == 422


def test_delete_conversation(client):
    s = new_session(client, "user_echo_555")
    say(client, "user_echo_555", s, "hi")
    assert client.delete(f"/api/sessions/{s}", params={"user_id": "user_echo_555"}).status_code == 200
    assert client.get("/api/sessions", params={"user_id": "user_echo_555"}).json() == []
