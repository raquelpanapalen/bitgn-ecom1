"""Assemble the Pydantic AI agent from its parts."""

import os

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from openai import AsyncOpenAI  # noqa: E402
from pydantic_ai import Agent  # noqa: E402
from pydantic_ai.models.openai import OpenAIResponsesModel  # noqa: E402
from pydantic_ai.providers.openai import OpenAIProvider  # noqa: E402

from ecom1.agent.v2.answer import Answer, add_answer_checks  # noqa: E402
from ecom1.agent.v2.deps import TrialDeps  # noqa: E402
from ecom1.agent.v2.hooks import guard_hooks  # noqa: E402
from ecom1.agent.v2.prompt import system_prompt  # noqa: E402
from ecom1.agent.v2.settings import MAX_OUTPUT_TOKENS, REQUEST_TIMEOUT_S  # noqa: E402
from ecom1.agent.v2.tools import act_tools, read_tools  # noqa: E402


def openai_model(name: str) -> OpenAIResponsesModel:
    client = AsyncOpenAI(timeout=REQUEST_TIMEOUT_S, max_retries=2)
    return OpenAIResponsesModel(name, provider=OpenAIProvider(openai_client=client))


def build_agent(model: str, hint: str = "") -> Agent[TrialDeps, Answer]:
    agent = Agent(
        openai_model(model),
        deps_type=TrialDeps,
        output_type=Answer,
        instructions=system_prompt(hint),
        model_settings={"max_tokens": MAX_OUTPUT_TOKENS},
        retries={"tools": 3, "output": 4},
        toolsets=[read_tools, act_tools],
        capabilities=[guard_hooks()],
    )
    add_answer_checks(agent)
    return agent


def build_reporter(model: str, hint: str = "") -> Agent[None, Answer]:
    """No tools, no reasoning: turns a stopped trial into a final answer."""
    return Agent(
        openai_model(model),
        output_type=Answer,
        instructions=system_prompt(hint),
        model_settings={"max_tokens": MAX_OUTPUT_TOKENS, "openai_reasoning_effort": "none"},
        retries={"output": 2},
    )
