"""Choose which AI model each role uses."""

import os

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from .config import settings
from .demo_model import DemoModel

ANTHROPIC = "anthropic:claude-opus-5-6"
OPENAI = "openai:gpt-6.2-sol"
DEMO = "demo:scripted"


def model_name(role: str) -> str:
    """The "provider:model" for "supervisor" or "specialist".

    A model named in the environment wins. Otherwise it depends on which API keys are set. With
    both, Claude supervises and GPT does the specialist work. That is safe to mix because the two
    only ever exchange plain text.
    """
    chosen = os.environ.get(f"{role.upper()}_MODEL")
    if chosen:
        return chosen
    has_anthropic = bool(os.environ.get("ANTHROPIC_API_KEY"))
    has_openai = bool(os.environ.get("OPENAI_API_KEY"))
    if has_anthropic and has_openai:
        return ANTHROPIC if role == "supervisor" else OPENAI
    if has_anthropic:
        return ANTHROPIC
    if has_openai:
        return OPENAI
    return DEMO


def is_demo() -> bool:
    return any(model_name(role).startswith("demo:") for role in ("supervisor", "specialist"))


def get_model(role: str) -> BaseChatModel:
    name = model_name(role)
    provider = name.split(":", 1)[0]
    if provider == "demo":
        return DemoModel()
    if provider == "ollama":
        return init_chat_model(name, base_url=settings.ollama_base_url)
    # Thinking counts towards max_tokens, so leave plenty of room.
    return init_chat_model(name, max_tokens=16_000, timeout=120, max_retries=3)
