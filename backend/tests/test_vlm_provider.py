"""VLM frame-description provider tests (Phase 16.1 follow-up): mocked HTTP."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Self

import pytest

from app.config import Settings
from app.providers.vision import get_vision_provider
from app.providers.vision.vlm import OllamaVLMProvider


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self) -> bytes:
        return self._data


@pytest.fixture()
def fake_ollama(monkeypatch):
    """Replace urllib.request.urlopen with a scriptable fake Ollama server."""
    state: dict = {
        "requests": [],
        "tags": {"models": [{"name": "llava:latest"}]},
        "response": {"response": "A person laughing at a desk."},
    }

    def fake_urlopen(request, timeout=None):
        url = request.full_url if hasattr(request, "full_url") else str(request)
        state["requests"].append((url, request))
        if url.endswith("/api/tags"):
            return FakeResponse(state["tags"])
        return FakeResponse(state["response"])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return state


def test_available_when_model_listed(fake_ollama) -> None:
    provider = OllamaVLMProvider(model="llava")
    assert provider.is_available() is True
    assert provider.name == "vlm"


def test_unavailable_when_model_missing(fake_ollama) -> None:
    fake_ollama["tags"] = {"models": [{"name": "llama3.2:latest"}]}
    assert OllamaVLMProvider(model="llava").is_available() is False


def test_unavailable_when_server_down(monkeypatch) -> None:
    def down(request, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", down)
    assert OllamaVLMProvider().is_available() is False


def test_describe_frame_sends_image_and_parses_response(tmp_path: Path, fake_ollama) -> None:
    frame = tmp_path / "frame.jpg"
    image_bytes = b"\xff\xd8\xff\xe0fake-jpeg"
    frame.write_bytes(image_bytes)
    fake_ollama["response"] = {"response": "  A   person laughing\n at a desk.  "}

    provider = OllamaVLMProvider(model="llava")
    description = provider.describe_frame(frame)

    assert description == "A person laughing at a desk."
    url, request = fake_ollama["requests"][0]
    assert url.endswith("/api/generate")
    body = json.loads(request.data.decode("utf-8"))
    assert body["model"] == "llava"
    assert body["images"] == [base64.b64encode(image_bytes).decode("ascii")]
    assert "Describe this video frame" in body["prompt"]


def test_describe_frame_missing_file_skips_http(tmp_path: Path, fake_ollama) -> None:
    provider = OllamaVLMProvider()
    assert provider.describe_frame(tmp_path / "missing.jpg") == ""
    assert fake_ollama["requests"] == []


def test_describe_frame_http_error_degrades_to_empty(tmp_path: Path, monkeypatch) -> None:
    frame = tmp_path / "frame.jpg"
    frame.write_bytes(b"jpeg-bytes")

    def boom(request, timeout=None):
        raise urllib.error.URLError("server exploded")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert OllamaVLMProvider().describe_frame(frame) == ""


def test_describe_frame_truncates_long_responses(tmp_path: Path, fake_ollama) -> None:
    frame = tmp_path / "frame.jpg"
    frame.write_bytes(b"jpeg-bytes")
    fake_ollama["response"] = {"response": "word " * 300}

    description = OllamaVLMProvider().describe_frame(frame)
    assert len(description) <= 500


def test_track_subjects_is_empty_for_vlm_provider() -> None:
    track = OllamaVLMProvider().track_subjects(Path("video.mp4"), duration_seconds=60.0)
    assert track.is_empty


def test_factory_selects_vlm_provider(fake_ollama) -> None:
    settings = Settings(
        vision_provider="vlm", vlm_model="llava", ollama_host="http://127.0.0.1:11434"
    )
    provider = get_vision_provider(settings)
    assert isinstance(provider, OllamaVLMProvider)
    assert provider.name == "vlm"
