"""Frozen-backend entry point for PyInstaller packaging (roadmap 20).

The packaged Electron shell launches this as ``longvid-backend.exe``;
in development the same ``app.main.run`` is reached via ``python -m app.main``.
"""

from app.main import run

if __name__ == "__main__":
    run()
