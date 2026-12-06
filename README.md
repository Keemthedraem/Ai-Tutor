# AI Tutor: Multi-Agent Tutor for Any Subject

**Python · Google ADK · Gemini · FastAPI · PostgreSQL (Supabase)**

An AI tutor that explains any subject step by step, checks your understanding, quizzes you and writes study notes. It **remembers each conversation**, and **many users can use it at once** with their conversations kept separate.

**🔗 Live demo:** _add your Render link here_ *(free hosting: may take ~1 min to wake up on first visit)*

![AI Tutor](docs/screenshot-welcome.png)

## Features

- **Dynamic Q&A for any subject:** the tutor first finds your topic and level, then teaches in small steps, ends with a check-your-understanding question, and adapts when you're confused. For homework-style problems it gives hints instead of handing over answers.
- **Context retention:** every message is saved to PostgreSQL through ADK's `DatabaseSessionService`, so the tutor sees the whole conversation. History survives server restarts and redeploys.
- **Multiple users:** each browser gets its own anonymous user ID, and every user can keep several conversations. The API only returns a conversation to the user who owns it.
- **Modular multi-agent design:** a main tutor agent delegates to two specialist agents, used as tools:
  - `quiz_master` writes practice quizzes with an answer key the student doesn't see
  - `study_notes` turns the session into concise study notes
- **Built for a free tier:** retries and friendly messages on Gemini rate limits, a per-user message limit, and a ~140 MB memory footprint that fits Render's free plan.

## Architecture

```mermaid
flowchart LR
    U1[Student A] & U2[Student B] --> UI[Chat page<br/>HTML + JS]
    UI -->|REST /api| API[FastAPI server]
    API --> R[ADK Runner]
    R --> T[tutor agent<br/>Gemini]
    T -->|AgentTool| Q[quiz_master agent]
    T -->|AgentTool| N[study_notes agent]
    R <-->|sessions + events per user| DB[(PostgreSQL<br/>Supabase)]
```

| Path | What it does |
|------|--------------|
| `tutor/agents.py` | Defines the three agents and wires the helpers in as tools |
| `tutor/prompts.py` | Teaching instructions for each agent |
| `app/main.py` | FastAPI server: chat, conversation list/history/delete, validation, rate limiting, error handling |
| `app/static/` | The chat page (conversation sidebar, Markdown replies, mobile layout, dark mode) |
| `tests/` | End-to-end API tests against a fake Gemini server, so they run offline with no API quota |
| `render.yaml` | One-click Render deployment (Blueprint) |

## Run it locally

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then paste your Gemini API key into .env
uvicorn app.main:app --reload      # open http://127.0.0.1:8000
```

With `DATABASE_URL` left empty, conversations are saved to a local SQLite file (`tutor.db`).

## Tests

```bash
pip install pytest httpx
pytest -q
```

The tests cover conversation memory, isolation between users, the quiz and notes helper agents, input validation and deleting conversations.

## Deploy (free)

You need a free [Gemini API key](https://aistudio.google.com/apikey), a free [Supabase](https://supabase.com) project and a free [Render](https://render.com) account. See **[SETUP.md](SETUP.md)** for the step-by-step guide.

## Notes and limits

- Users are anonymous: the ID lives in the browser, so clearing site data starts fresh. Adding login (e.g. Supabase Auth) would be the next step for a production app.
- On the free Gemini tier, Google may use prompts to improve its products. Don't enter personal or sensitive information.
- Free Render services sleep after 15 minutes without traffic, so the first visit after that takes about a minute.
