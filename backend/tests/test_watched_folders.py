"""Watched folder tests (roadmap 14.1): registration, scanning, auto chain."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from app.workers.watcher import FolderWatcher

TERMINAL = {"completed", "failed", "cancelled"}


def create_project(client, name: str = "Batch") -> dict:
    response = client.post("/api/projects", json={"name": name})
    assert response.status_code == 201
    return response.json()


def add_folder(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/watched-folders", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def scan(client, folder_id: int) -> list[dict]:
    response = client.post(f"/api/watched-folders/{folder_id}/scan")
    assert response.status_code == 200, response.text
    return response.json()


def wait_for_chain(client, video_id: int, timeout: float = 120.0) -> list[dict]:
    """Wait until every auto-chain stage has run and settled."""
    expected = {"extract_audio", "transcribe", "analyze_events", "generate_candidates"}
    deadline = time.monotonic() + timeout
    jobs: list[dict] = []
    while time.monotonic() < deadline:
        jobs = client.get(f"/api/jobs/video/{video_id}").json()
        types = {job["type"] for job in jobs}
        if expected <= types and all(job["status"] in TERMINAL for job in jobs):
            return jobs
        time.sleep(0.05)
    raise AssertionError(f"Auto chain never settled (last: {jobs})")


@pytest.fixture()
def watch_dir(tmp_path, synthetic_video) -> Path:
    folder = tmp_path / "recordings"
    folder.mkdir()
    shutil.copy(synthetic_video, folder / "first.mp4")
    return folder


def test_add_list_and_pause_watched_folder(client, watch_dir: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)
    assert folder["path"] == str(watch_dir.resolve())
    assert folder["enabled"] is True
    assert folder["imported_count"] == 0

    listed = client.get(f"/api/projects/{project['id']}/watched-folders").json()
    assert [item["id"] for item in listed] == [folder["id"]]

    paused = client.patch(f"/api/watched-folders/{folder['id']}", json={"enabled": False})
    assert paused.status_code == 200
    assert paused.json()["enabled"] is False


def test_add_rejects_relative_and_missing_folders(client, tmp_path: Path) -> None:
    project = create_project(client)
    for path in ("relative/recordings", str(tmp_path / "missing")):
        response = client.post(
            f"/api/projects/{project['id']}/watched-folders", json={"path": path}
        )
        assert response.status_code == 400


def test_add_rejects_duplicate_folder(client, watch_dir: Path) -> None:
    project = create_project(client)
    add_folder(client, project["id"], watch_dir)
    response = client.post(
        f"/api/projects/{project['id']}/watched-folders",
        json={"path": str(watch_dir)},
    )
    assert response.status_code == 400
    assert "already" in response.json()["detail"]


def test_scan_imports_new_video_and_runs_auto_chain(client, watch_dir: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)

    imported = scan(client, folder["id"])
    assert len(imported) == 1
    assert imported[0]["filename"] == "first.mp4"

    videos = client.get(f"/api/projects/{project['id']}/videos").json()
    assert [video["id"] for video in videos] == [imported[0]["id"]]

    jobs = wait_for_chain(client, imported[0]["id"])
    assert all(job["status"] == "completed" for job in jobs)

    refreshed = client.get(f"/api/projects/{project['id']}/watched-folders").json()[0]
    assert refreshed["imported_count"] == 1
    assert refreshed["last_scan_at"] is not None
    assert refreshed["last_error"] is None


def test_rescan_skips_seen_files(client, watch_dir: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)
    imported = scan(client, folder["id"])
    assert len(imported) == 1
    wait_for_chain(client, imported[0]["id"])
    assert scan(client, folder["id"]) == []


def test_scan_imports_only_new_files(client, watch_dir: Path, synthetic_video: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)
    first = scan(client, folder["id"])[0]
    wait_for_chain(client, first["id"])

    nested = watch_dir / "nested"
    nested.mkdir()
    shutil.copy(synthetic_video, nested / "second.mov")

    imported = scan(client, folder["id"])
    assert [video["filename"] for video in imported] == ["second.mov"]
    wait_for_chain(client, imported[0]["id"])
    refreshed = client.get(f"/api/projects/{project['id']}/watched-folders").json()[0]
    assert refreshed["imported_count"] == 2


def test_scan_ignores_non_video_files_and_records_bad_imports(client, watch_dir: Path) -> None:
    project = create_project(client)
    (watch_dir / "notes.txt").write_text("not a video", encoding="utf-8")
    (watch_dir / "broken.mp4").write_bytes(b"not really an mp4")

    folder = add_folder(client, project["id"], watch_dir)
    imported = scan(client, folder["id"])

    assert [video["filename"] for video in imported] == ["first.mp4"]
    wait_for_chain(client, imported[0]["id"])
    refreshed = client.get(f"/api/projects/{project['id']}/watched-folders").json()[0]
    assert refreshed["imported_count"] == 2  # the broken file is recorded as seen
    assert "broken.mp4" in (refreshed["last_error"] or "")
    assert len(scan(client, folder["id"])) == 0  # no repeated failure loop


def test_remove_watched_folder_keeps_imports(client, watch_dir: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)
    imported = scan(client, folder["id"])
    wait_for_chain(client, imported[0]["id"])

    response = client.delete(f"/api/watched-folders/{folder['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/projects/{project['id']}/watched-folders").json() == []
    assert len(client.get(f"/api/projects/{project['id']}/videos").json()) == 1

    assert client.post(f"/api/watched-folders/{folder['id']}/scan").status_code == 404


def test_poller_scan_once_imports(client, watch_dir: Path) -> None:
    project = create_project(client)
    folder = add_folder(client, project["id"], watch_dir)

    poller = FolderWatcher(interval_seconds=3600)
    assert poller.scan_once() == 1
    video_id = client.get(f"/api/projects/{project['id']}/videos").json()[0]["id"]
    wait_for_chain(client, video_id)

    refreshed = client.get(f"/api/projects/{project['id']}/watched-folders").json()[0]
    assert refreshed["id"] == folder["id"]
    assert refreshed["imported_count"] == 1
