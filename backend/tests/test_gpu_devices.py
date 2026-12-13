"""Local GPU utilization tests: device resolution, num_gpu, hw encode fallback."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from app.config import Settings
from app.providers.transcription.whisper import FasterWhisperProvider
from app.services import ffmpeg_service
from app.services.devices import resolve_whisper_device
from app.services.ffmpeg_service import _resolve_h264_encoder


class TestResolveWhisperDevice:
    def test_auto_uses_cuda_when_visible(self) -> None:
        assert resolve_whisper_device("auto", "auto", cuda_count=2) == ("cuda", "float16")

    def test_auto_uses_cpu_when_no_cuda(self) -> None:
        assert resolve_whisper_device("auto", "auto", cuda_count=0) == ("cpu", "int8")

    def test_explicit_cuda_falls_back_without_gpu(self) -> None:
        assert resolve_whisper_device("cuda", "float16", cuda_count=0) == ("cpu", "float16")

    def test_explicit_values_preserved(self) -> None:
        assert resolve_whisper_device("cpu", "int8", cuda_count=3) == ("cpu", "int8")
        assert resolve_whisper_device("cuda", "int8", cuda_count=1) == ("cuda", "int8")


def test_transcription_factory_resolves_auto_device(monkeypatch) -> None:
    from app.providers.transcription import factory
    from app.services import devices

    monkeypatch.setattr(devices, "cuda_device_count", lambda: 2)
    settings = Settings(
        transcription_provider="whisper",
        whisper_device="auto",
        whisper_compute_type="auto",
        whisper_model="tiny",
    )
    # Bypass cache from earlier tests with the same key shape.
    factory._CACHE.clear()
    provider = factory.get_transcription_provider(settings)
    assert isinstance(provider, FasterWhisperProvider)
    assert provider._device == "cuda"
    assert provider._compute_type == "float16"


class TestResolveH264Encoder:
    def test_auto_prefers_nvenc_then_qsv_then_amf(self) -> None:
        assert _resolve_h264_encoder("auto", {"h264_nvenc", "h264_qsv"}) == "h264_nvenc"
        assert _resolve_h264_encoder("auto", {"h264_amf"}) == "h264_amf"
        assert _resolve_h264_encoder("auto", {"libx264"}) == "libx264"
        assert _resolve_h264_encoder("auto", set()) == "libx264"

    def test_explicit_encoder_trusted(self) -> None:
        assert _resolve_h264_encoder("h264_qsv", set()) == "h264_qsv"
        assert _resolve_h264_encoder("libx264", {"h264_nvenc"}) == "libx264"


def test_cut_clip_falls_back_to_libx264_when_hw_fails(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"fake")
    output = tmp_path / "out.mp4"
    calls: list[list[str]] = []

    def fake_run(command, timeout=0):
        calls.append(list(command))
        if "h264_nvenc" in command:
            return SimpleNamespace(returncode=1, stderr="no nvenc device", stdout="")
        output.write_bytes(b"encoded")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(ffmpeg_service, "_run", fake_run)
    monkeypatch.setattr(ffmpeg_service, "_h264_encoder", lambda: "h264_nvenc")
    monkeypatch.setattr(
        ffmpeg_service,
        "get_settings",
        lambda: SimpleNamespace(ffmpeg_path="ffmpeg", ffmpeg_encoder="h264_nvenc"),
    )

    result = ffmpeg_service.cut_clip(source, output, 0.0, 1.0, video_filters=["scale=320:240"])

    assert result == output
    assert len(calls) == 2
    assert "h264_nvenc" in calls[0]
    assert "libx264" in calls[1]


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self) -> bytes:
        return self._data


def test_ollama_num_gpu_passed_in_options(monkeypatch) -> None:
    from app.providers.llm.ollama import OllamaProvider

    captured: dict = {}

    def fake_urlopen(request, timeout=None):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse(
            {
                "response": json.dumps(
                    {
                        "is_highlight": True,
                        "score": 0.9,
                        "category": "reaction",
                        "reason": "strong",
                    }
                )
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaProvider(host="http://127.0.0.1:11434", num_gpu=42)
    provider.judge_window("window text")
    assert captured["body"]["options"]["num_gpu"] == 42

    provider_default = OllamaProvider(host="http://127.0.0.1:11434")
    provider_default.judge_window("window text")
    assert "num_gpu" not in captured["body"]["options"]
