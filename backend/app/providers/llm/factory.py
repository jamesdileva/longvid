"""LLM provider registry."""

from __future__ import annotations

import threading

from app.config import Settings
from app.providers.llm.base import LLMProvider
from app.providers.llm.fake import FakeLLMProvider
from app.providers.llm.ollama import OllamaProvider

_PROVIDERS: dict[str, type[LLMProvider]] = {
    "ollama": OllamaProvider,
    "fake": FakeLLMProvider,
}


class ProviderUnavailableError(RuntimeError):
    """Raised when the configured provider cannot be used."""


# Instances are cached per configuration (roadmap 19) so repeated pipeline
# stages reuse one provider object instead of rebuilding it per window.
_CACHE: dict[tuple, LLMProvider] = {}
_CACHE_LOCK = threading.Lock()


def _cache_key(settings: Settings) -> tuple:
    if settings.llm_provider == "ollama":
        return (
            "ollama",
            settings.ollama_host,
            settings.ollama_model,
            settings.ollama_timeout_seconds,
            settings.llm_temperature,
            settings.ollama_num_gpu,
        )
    return (settings.llm_provider,)


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Return the cached configured provider, or raise if it cannot run."""
    provider_cls = _PROVIDERS.get(settings.llm_provider)
    if provider_cls is None:
        available = ", ".join(sorted(_PROVIDERS))
        raise ProviderUnavailableError(
            f"Unknown LLM provider '{settings.llm_provider}'. Available: {available}."
        )
    key = _cache_key(settings)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        provider = _build(provider_cls, settings)
        if not provider.is_available():
            raise ProviderUnavailableError(
                f"LLM provider '{settings.llm_provider}' is not available "
                f"(is Ollama running at {settings.ollama_host}?)."
            )
        _CACHE[key] = provider
        return provider


def _build(provider_cls: type[LLMProvider], settings: Settings) -> LLMProvider:
    if provider_cls is OllamaProvider:
        return OllamaProvider(
            host=settings.ollama_host,
            model=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
            temperature=settings.llm_temperature,
            num_gpu=settings.ollama_num_gpu,
        )
    return provider_cls()
