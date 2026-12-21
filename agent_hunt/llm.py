"""Optional, user-selected LLM provider for analysis and repair suggestions."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

PROVIDERS = {
    "claude": {
        "base_url": "",
        "model": "claude-opus-5-5",
        "key_env": None,
    },
    "anthropic": {
        "base_url": "",
        "model": "claude-opus-5-5",
        "key_env": None,
    },
    "openai-compatible": {
        "base_url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini",
        "key_env": "OPENAI_API_KEY",
    },
    "custom": {
        "base_url": "",
        "model": "",
        "key_env": None,
    },
}


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class LLMConfig:
    provider: str = "claude"
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    temperature: float = 0.0
    max_tokens: int = 2000

    def __post_init__(self) -> None:
        self.temperature = _as_float(self.temperature, 0.0)
        self.max_tokens = _as_int(self.max_tokens, 2000)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "LLMConfig":
        target = Path(path or "agent-hunt.toml")
        if not target.exists():
            return cls(provider=os.environ.get("AGENT_HUNT_LLM_PROVIDER", "anthropic"))
        data = _load_toml(target)
        section = data.get("llm", {})
        return cls(**{key: value for key, value in section.items() if key in cls.__dataclass_fields__})

    def resolved(self) -> dict[str, str]:
        provider = PROVIDERS.get(self.provider, PROVIDERS["custom"])
        key_env = self.api_key_env or provider["key_env"]
        if self.provider in {"claude", "anthropic"}:
            key_env = key_env or "ANTHROPIC_API_KEY"
        api_key = os.environ.get(key_env or "", "")
        if not api_key and key_env:
            api_key = _stored_secret(key_env)
        return {
            "provider": self.provider,
            "model": self.model or os.environ.get("AGENT_HUNT_LLM_MODEL") or provider["model"],
            "base_url": self.base_url or os.environ.get("AGENT_HUNT_LLM_BASE_URL") or provider["base_url"],
            "api_key": api_key,
            "key_env": key_env or "",
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def ask(config: LLMConfig, system: str, user: str) -> str:
    """Call the selected provider. The model is optional and never mutates files."""
    settings = config.resolved()
    if config.provider in {"claude", "anthropic"}:
        return _ask_claude_sdk(settings, system, user, config)
    if not settings["base_url"]:
        raise ValueError("set llm.base_url in agent-hunt.toml for openai-compatible/custom providers")
    payload = _openai_payload(settings["model"], system, user, config)
    headers = {"Content-Type": "application/json"}
    if settings["api_key"]:
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    request = Request(
        settings["base_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urlopen(request, timeout=60) as response:  # noqa: S310 - user-selected endpoint
        body = json.loads(response.read())
    return _openai_text(body)


def _ask_claude_sdk(settings: dict[str, str], system: str, user: str, config: LLMConfig) -> str:
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError("install anthropic SDK: pip install anthropic") from exc

    client = anthropic.Anthropic(api_key=settings["api_key"] or None, base_url=settings["base_url"] or None)
    response = client.messages.create(
        model=settings["model"],
        max_tokens=config.max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "medium"},
    )
    return "".join(block.text for block in response.content if getattr(block, "type", None) == "text")


def _openai_payload(model: str, system: str, user: str, config: LLMConfig) -> dict[str, Any]:
    return {
        "model": model,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }


def _openai_text(body: dict[str, Any]) -> str:
    choices = body.get("choices") or []
    if not choices:
        return ""
    return (choices[0].get("message") or {}).get("content") or ""


def _stored_secret(key_env: str) -> str:
    """Look up a saved credential from the local SQLite store when env is empty."""
    try:
        from . import storage

        if not (Path.cwd() / storage.DB_FILE).exists():
            return ""
        return storage.get_credential(key_env)
    except Exception:
        return ""


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        import tomllib
    except ImportError:  # pragma: no cover - Python <3.11
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))
