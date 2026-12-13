"""Settings endpoint tests (roadmap 20): effective config, no secrets."""

from __future__ import annotations


def test_settings_reports_effective_configuration(client) -> None:
    response = client.get("/api/settings")

    assert response.status_code == 200, response.text
    body = response.json()
    # Test env pins deterministic providers (see conftest isolated_env).
    assert body["llm_provider"] == "fake"
    assert body["transcription_provider"] == "synthetic"
    assert body["vision_provider"] == "synthetic"
    assert body["host"] == "127.0.0.1"
    assert body["port"] == 8790
    assert body["whisper_device"] == "auto"
    assert body["whisper_compute_type"] == "auto"
    assert isinstance(body["cuda_device_count"], int)
    assert body["ollama_num_gpu"] is None
    assert body["ffmpeg_encoder"] == "auto"
    assert body["ffmpeg_available"] is True
    assert body["ffprobe_available"] is True
    # No secret-shaped fields leak into the read model.
    assert not any("key" in field or "secret" in field or "token" in field for field in body)
