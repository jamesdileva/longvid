"""Vision provider registry.

Selected via ``LONGVID_VISION_PROVIDER`` (``opencv`` default, ``synthetic``
for tests). Importing this module never imports OpenCV — availability is probed
lazily so the app runs without the optional dependency.
"""

from __future__ import annotations

import threading

from app.config import Settings
from app.providers.vision.base import SubjectSample, SubjectTrack, VisionProvider
from app.providers.vision.opencv import OpenCVVisionProvider
from app.providers.vision.synthetic import SyntheticVisionProvider
from app.providers.vision.vlm import OllamaVLMProvider

__all__ = [
    "SubjectSample",
    "SubjectTrack",
    "VisionProvider",
    "VisionProviderUnavailableError",
    "get_vision_provider",
]

_PROVIDERS: dict[str, type[VisionProvider]] = {
    "opencv": OpenCVVisionProvider,
    "synthetic": SyntheticVisionProvider,
    "vlm": OllamaVLMProvider,
}


class VisionProviderUnavailableError(RuntimeError):
    """Raised when the configured vision provider cannot be used."""


# Instances are cached per configuration (roadmap 19): the OpenCV provider
# caches its Haar cascade on the instance, so reuse avoids rebuilding it.
_CACHE: dict[tuple, VisionProvider] = {}
_CACHE_LOCK = threading.Lock()


def _cache_key(settings: Settings) -> tuple:
    if settings.vision_provider == "opencv":
        return (
            "opencv",
            settings.vision_sample_interval_seconds,
            settings.vision_min_confidence,
        )
    if settings.vision_provider == "synthetic":
        return ("synthetic", settings.vision_sample_interval_seconds)
    if settings.vision_provider == "vlm":
        return (
            "vlm",
            settings.ollama_host,
            settings.vlm_model,
            settings.ollama_timeout_seconds,
            settings.ollama_num_gpu,
        )
    return (settings.vision_provider,)


def get_vision_provider(settings: Settings) -> VisionProvider:
    """Return the cached configured provider, verifying it is usable."""
    provider_cls = _PROVIDERS.get(settings.vision_provider)
    if provider_cls is None:
        available = ", ".join(sorted(_PROVIDERS))
        raise VisionProviderUnavailableError(
            f"Unknown vision provider '{settings.vision_provider}'. Available: {available}."
        )
    key = _cache_key(settings)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        provider = _build(provider_cls, settings)
        if not provider.is_available():
            raise VisionProviderUnavailableError(
                f"Vision provider '{settings.vision_provider}' is not available. "
                "Install it (pip install backend[vision]) or set "
                "LONGVID_VISION_PROVIDER=synthetic."
            )
        _CACHE[key] = provider
        return provider


def _build(provider_cls: type[VisionProvider], settings: Settings) -> VisionProvider:
    if provider_cls is OpenCVVisionProvider:
        return OpenCVVisionProvider(
            sample_interval_seconds=settings.vision_sample_interval_seconds,
            min_confidence=settings.vision_min_confidence,
        )
    if provider_cls is SyntheticVisionProvider:
        return SyntheticVisionProvider(
            sample_interval_seconds=settings.vision_sample_interval_seconds
        )
    if provider_cls is OllamaVLMProvider:
        return OllamaVLMProvider(
            host=settings.ollama_host,
            model=settings.vlm_model,
            timeout_seconds=settings.ollama_timeout_seconds,
            num_gpu=settings.ollama_num_gpu,
        )
    return provider_cls()
