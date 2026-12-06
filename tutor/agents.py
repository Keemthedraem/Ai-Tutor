"""The tutor's agents: one main tutor that delegates to two specialist helper agents.

    tutor (root)
     ├── quiz_master   (AgentTool) writes practice quizzes + answer key
     └── study_notes   (AgentTool) turns the session into study notes
"""
import logging
import os
import time
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models import Gemini
from google.adk.tools.agent_tool import AgentTool
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import errors as genai_errors
from google.genai import types

from . import prompts

log = logging.getLogger("ai-tutor")

# Any Gemini model on the free tier works. Change it with the GEMINI_MODEL setting.
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Free-tier models to try, in order, when the main one is overloaded (503) or rate-limited (429)
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(",") if m.strip()]
# Only for automated tests: points the agents at a local fake Gemini server.
_TEST_BASE_URL = os.getenv("GEMINI_BASE_URL") or None


# Give up on a single model call after this long and try the next model
CALL_TIMEOUT_SECONDS = int(os.getenv("MODEL_CALL_TIMEOUT_SECONDS", "25"))

# Model name -> time until which it's skipped after failing (shared by all agents)
_busy_until: dict[str, float] = {}
BUSY_COOLDOWN_SECONDS = 60
MISSING_COOLDOWN_SECONDS = 3600  # a model name the API doesn't recognize


def is_timeout(e: BaseException) -> bool:
    """True for any network timeout (the HTTP library's own types, or Python's)."""
    return isinstance(e, TimeoutError) or "Timeout" in type(e).__name__


class FallbackGemini(Gemini):
    """Gemini that switches to the next model in FALLBACK_MODELS when one is busy."""

    fallback_models: list[str] = []

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        candidates = [self.model] + [m for m in self.fallback_models if m != self.model]
        now = time.monotonic()
        # Skip models that were busy a moment ago, unless every model was
        models = [m for m in candidates if _busy_until.get(m, 0) <= now] or candidates
        for i, name in enumerate(models):
            llm_request.model = name
            if llm_request.config:  # per-call time limit, so one slow model can't stall the reply
                llm_request.config.http_options = llm_request.config.http_options or types.HttpOptions()
                llm_request.config.http_options.timeout = CALL_TIMEOUT_SECONDS * 1000
            started = time.monotonic()
            try:
                async for response in super().generate_content_async(llm_request, stream):
                    yield response
                log.info("Model %s answered in %.1fs", name, time.monotonic() - started)
                return
            except Exception as e:  # noqa: BLE001 (sorted below)
                code = getattr(e, "code", None)
                if isinstance(e, genai_errors.ClientError):
                    if code not in (404, 429):
                        raise  # e.g. a bad API key: switching models won't help
                elif not (isinstance(e, genai_errors.ServerError) or is_timeout(e)):
                    raise
                reason = "timed out" if code is None else f"error {code}"
                cooldown = MISSING_COOLDOWN_SECONDS if code == 404 else BUSY_COOLDOWN_SECONDS
                _busy_until[name] = time.monotonic() + cooldown
                if i == len(models) - 1:
                    log.warning("Model %s %s after %.1fs; no models left to try", name, reason,
                                time.monotonic() - started)
                    raise
                log.warning("Model %s %s after %.1fs; trying %s", name, reason,
                            time.monotonic() - started, models[i + 1])


def _model() -> Gemini:
    return FallbackGemini(
        model=MODEL_NAME,
        fallback_models=FALLBACK_MODELS,
        base_url=_TEST_BASE_URL,
        # One quick retry per model on temporary errors, then move on to the next model
        retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1, max_delay=4),
    )


def _config(temperature: float) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(temperature=temperature, max_output_tokens=2048)


quiz_master = LlmAgent(
    name="quiz_master",
    model=_model(),
    description="Writes a practice quiz. Input: topic, student's level, number of questions and preferred style. "
                "Returns the questions plus an answer key for the tutor.",
    instruction=prompts.QUIZ_MASTER,
    generate_content_config=_config(0.7),
)

study_notes = LlmAgent(
    name="study_notes",
    model=_model(),
    description="Turns what was covered in the session into concise study notes. "
                "Input: all topics, key points, examples and mistakes from the conversation.",
    instruction=prompts.STUDY_NOTES,
    generate_content_config=_config(0.3),
)

root_agent = LlmAgent(
    name="tutor",
    model=_model(),
    description="An AI tutor for any subject.",
    instruction=prompts.TUTOR,
    tools=[AgentTool(quiz_master), AgentTool(study_notes)],
    generate_content_config=_config(0.4),
)
