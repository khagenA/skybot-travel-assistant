"""Explicit opt-in for any request to a model provider."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROVIDER_KEYS = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY"}


@dataclass(frozen=True)
class Settings:
    provider: str | None = None
    model: str = ""
    api_key: str = field(default="", repr=False)
    notice: str = ""


def read_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env", override=False)
        env = os.environ
    if env.get("APP_ENV") == "test" or env.get("SKYBOT_MODE", "offline") == "offline":
        return Settings()
    if env.get("SKYBOT_MODE") != "llm":
        return Settings(notice="Unknown operating mode. Using offline mode.")
    provider = env.get("SKYBOT_PROVIDER", "").strip().lower()
    model = env.get("SKYBOT_MODEL", "").strip()
    key = env.get(PROVIDER_KEYS.get(provider, ""), "").strip()
    if provider not in PROVIDER_KEYS or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", model):
        return Settings(notice="Select Gemini or OpenAI and set a model ID. Using offline mode.")
    if not key or key == "replace-me":
        return Settings(notice="The selected provider has no API key. Using offline mode.")
    return Settings(provider=provider, model=model, api_key=key)
