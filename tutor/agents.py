"""The tutor's agents: one main tutor that delegates to two specialist helper agents.

    tutor (root)
     ├── quiz_master   (AgentTool) writes practice quizzes + answer key
     └── study_notes   (AgentTool) turns the session into study notes
"""
import os

from google.adk.agents import LlmAgent
from google.adk.models import Gemini
from google.adk.tools.agent_tool import AgentTool
from google.genai import types

from . import prompts

# Any Gemini model on the free tier works. Change it with the GEMINI_MODEL setting.
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Only for automated tests: points the agents at a local fake Gemini server.
_TEST_BASE_URL = os.getenv("GEMINI_BASE_URL") or None


def _model() -> Gemini:
    return Gemini(
        model=MODEL_NAME,
        base_url=_TEST_BASE_URL,
        # Retry briefly on free-tier rate limits (429) and temporary server errors
        retry_options=types.HttpRetryOptions(attempts=3, initial_delay=2, max_delay=10),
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
