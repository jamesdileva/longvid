"""Provider registry."""

from __future__ import annotations

import threading

from app.config import Settings
from app.providers.transcription.base import TranscriptionProvider
from app.providers.transcription.synthetic import SyntheticTranscriptionProvider
from app.providers.transcription.whisper import FasterWhisperProvider
from app.services.devices import resolve_whisper_device

_PROVIDERS: dict[str, type[TranscriptionProvider]] = {
    "whisper": FasterWhisperProvider,
    "synthetic": SyntheticTranscriptionProvider,
}


class ProviderUnavailableError(RuntimeError):
    """Raised when the configured provider cannot be used."""


# Provider instances are cached per configuration (roadmap 19): building a
# FasterWhisperProvider is cheap, but its lazily loaded model is not — a new
# instance per job used to reload the model on every transcription.
_CACHE: dict[tuple, TranscriptionProvider] = {}
_CACHE_LOCK = threading.Lock()


def _cache_key(settings: Settings) -> tuple:
    if settings.transcription_provider == "whisper":
        return (
            "whisper",
            settings.whisper_model,
            settings.whisper_device,
            settings.whisper_compute_type,
        )
    if settings.transcription_provider == "synthetic":
        return ("synthetic", settings.synthetic_segment_seconds)
    return (settings.transcription_provider,)


def get_transcription_provider(settings: Settings) -> TranscriptionProvider:
    """Return the cached configured provider, verifying it is usable."""
    provider_cls = _PROVIDERS.get(settings.transcription_provider)
    if provider_cls is None:
        available = ", ".join(sorted(_PROVIDERS))
        raise ProviderUnavailableError(
            f"Unknown transcription provider '{settings.transcription_provider}'. "
            f"Available: {available}."
        )
    key = _cache_key(settings)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        provider = _build(provider_cls, settings)
        if not provider.is_available():
            raise ProviderUnavailableError(
                f"Transcription provider '{settings.transcription_provider}' is not available. "
                "Install it (pip install backend[whisper]) or set "
                "LONGVID_TRANSCRIPTION_PROVIDER=synthetic."
            )
        _CACHE[key] = provider
        return provider


def _build(provider_cls: type[TranscriptionProvider], settings: Settings) -> TranscriptionProvider:
    if provider_cls is FasterWhisperProvider:
        device, compute_type = resolve_whisper_device(
            settings.whisper_device, settings.whisper_compute_type
        )
        return FasterWhisperProvider(
            model_size=settings.whisper_model,
            device=device,
            compute_type=compute_type,
        )
    if provider_cls is SyntheticTranscriptionProvider:
        return SyntheticTranscriptionProvider(segment_seconds=settings.synthetic_segment_seconds)
    return provider_cls()
