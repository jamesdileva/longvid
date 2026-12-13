"""Local device detection for GPU utilization (roadmap 19/GPU follow-up).

Whisper is the main in-process consumer whose device we control directly:
``auto`` resolves to CUDA when CTranslate2 can see a GPU, else CPU, with
compute types matched to the device. Explicit CUDA requests that cannot
be satisfied fall back to CPU instead of failing the transcription job.
(The Ollama-hosted models — LLM and VLM — use whatever GPU their server
sees; ``LONGVID_OLLAMA_NUM_GPU`` optionally caps layers offloaded there.)
"""

from __future__ import annotations

import logging

logger = logging.getLogger("longvid.devices")


def cuda_device_count() -> int:
    """Number of CUDA devices visible to CTranslate2 (0 when unavailable)."""
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count() or 0)
    except Exception:  # noqa: BLE001 - optional dependency absent or broken driver
        return 0


def resolve_whisper_device(
    requested_device: str,
    requested_compute: str,
    *,
    cuda_count: int | None = None,
) -> tuple[str, str]:
    """Resolve (device, compute_type) for faster-whisper.

    ``auto`` device picks CUDA when visible, else CPU; ``auto`` compute
    picks float16 on CUDA and int8 on CPU. Explicit CUDA with no visible
    GPU falls back to CPU so transcription still completes.
    """
    count = cuda_device_count() if cuda_count is None else cuda_count
    device = (requested_device or "auto").lower()
    compute = (requested_compute or "auto").lower()
    if device == "auto":
        device = "cuda" if count > 0 else "cpu"
    if device == "cuda" and count == 0:
        logger.warning("CUDA requested for Whisper but none visible; falling back to CPU")
        device = "cpu"
    if compute == "auto":
        compute = "float16" if device == "cuda" else "int8"
    return device, compute
