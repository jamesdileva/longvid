"""Background folder poller (roadmap 14.1).

A single daemon thread scans enabled watched folders on an interval. The poll
interval is intentionally coarse: video files can still be copying when a
folder event fires, so a periodic scan of stable files avoids partially
written imports.
"""

from __future__ import annotations

import logging
import threading

from app.database import get_sessionmaker
from app.services import watched_folders as watcher_service

logger = logging.getLogger("longvid.watcher")


class FolderWatcher:
    """Periodic in-process scanner for watched folders."""

    def __init__(self, interval_seconds: float) -> None:
        self._interval = max(interval_seconds, 1.0)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            name="longvid-folder-watcher",
            daemon=True,
        )

    def start(self) -> None:
        """Start polling (idempotent while running)."""
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        """Ask the thread to finish and wait briefly for it."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)

    def scan_once(self) -> int:
        """Run one scan cycle; returns the number of imported videos."""
        db = get_sessionmaker()()
        try:
            return watcher_service.scan_all_watched_folders(db)
        finally:
            db.close()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.scan_once()
            except Exception:  # a scan failure must never kill the poller
                logger.exception("Watched folder scan failed")


_watcher: FolderWatcher | None = None
_lock = threading.Lock()


def start_watcher(interval_seconds: float) -> FolderWatcher:
    """Start the process-wide watcher, creating it on first use."""
    global _watcher
    with _lock:
        if _watcher is None:
            _watcher = FolderWatcher(interval_seconds)
            _watcher.start()
            logger.info("Folder watcher started (interval %.1fs)", interval_seconds)
        return _watcher


def stop_watcher() -> None:
    """Stop and clear the process-wide watcher (tests/shutdown)."""
    global _watcher
    with _lock:
        if _watcher is not None:
            _watcher.stop()
            _watcher = None
            logger.info("Folder watcher stopped")
