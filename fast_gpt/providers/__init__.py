"""Factory dei provider AI."""

from .base import BaseProvider
from .gemini import GeminiProvider
from .openrouter import OpenRouterProvider


def get_provider(config, provider_name: str | None = None) -> BaseProvider:
    name = provider_name or config.provider
    if name == "gemini":
        return GeminiProvider(config)
    if name == "openrouter":
        return OpenRouterProvider(config)
    raise ValueError(f"Provider sconosciuto: {name!r}")
