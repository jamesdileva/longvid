"""Ollama vision-language provider — semantic frame descriptions (roadmap 16.1+).

Sends one sampled frame to a local Ollama vision model (llava,
llama3.2-vision, moondream, ...) and returns its one/two-sentence reading
of the scene: subjects, action, setting. That is the visual *meaning* the
OpenCV statistics provider cannot give (brightness/detail/face-count vs.
"person celebrating at a desk"). Subject tracking is not this provider's
job — ``track_subjects`` returns an empty track so reframing falls back
to the static crop, exactly as when OpenCV is unavailable.

Selection: ``LONGVID_VISION_PROVIDER=vlm`` with ``LONGVID_VLM_MODEL``.
Availability probes Ollama's model list; per-frame failures degrade to an
empty description so multimodal analysis falls back to text-only.
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path

from app.providers.vision.base import SubjectTrack, VisionProvider

logger = logging.getLogger("longvid.vision.vlm")

_PROMPT = (
    "Describe this video frame briefly for a highlight clip editor: "
    "who or what is visible, what is happening, and the setting. "
    "One or two sentences, no preamble."
)
_MAX_DESCRIPTION_CHARS = 500


class OllamaVLMProvider(VisionProvider):
    """Frame description via a local Ollama vision model over HTTP."""

    def __init__(
        self,
        host: str = "http://127.0.0.1:11434",
        model: str = "llava",
        timeout_seconds: float = 120.0,
        num_gpu: int | None = None,
    ) -> None:
        self._host = host.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds
        self._num_gpu = num_gpu

    @property
    def name(self) -> str:
        return "vlm"

    def is_available(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self._host}/api/tags", timeout=3) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, HTTPException, ValueError):
            return False
        names = [entry.get("name", "") for entry in payload.get("models", [])]
        return any(name == self._model or name.startswith(f"{self._model}:") for name in names)

    def track_subjects(self, video_path: Path, *, duration_seconds: float) -> SubjectTrack:
        # Descriptions only; tracking stays with OpenCV/synthetic providers.
        return SubjectTrack(samples=())

    def describe_frame(self, image_path: Path) -> str:
        try:
            image_bytes = image_path.read_bytes()
        except OSError:
            return ""
        options: dict = {"temperature": 0.2}
        if self._num_gpu is not None:
            options["num_gpu"] = self._num_gpu
        body = {
            "model": self._model,
            "prompt": _PROMPT,
            "images": [base64.b64encode(image_bytes).decode("ascii")],
            "stream": False,
            "options": options,
        }
        request = urllib.request.Request(
            f"{self._host}/api/generate",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, HTTPException, ValueError) as exc:
            logger.warning("VLM frame description failed for %s: %s", image_path, exc)
            return ""
        text = " ".join(str(payload.get("response", "")).split())
        return text[:_MAX_DESCRIPTION_CHARS].rstrip()
