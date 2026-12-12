"""Native desktop window (pywebview) around the local engine.
`python -m arcloop_cad.desktop` — dev / lightweight path. The production
installer uses the Tauri shell in desktop/ with the PyInstaller engine sidecar."""
from __future__ import annotations

import os
import threading
import time
import urllib.request


def _wait(url: str, timeout: float = 60) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("engine did not start")


def main() -> None:
    port = os.environ.setdefault("ARCLOOP_PORT", "8765")
    from .app.server import main as serve
    threading.Thread(target=serve, daemon=True).start()
    _wait(f"http://127.0.0.1:{port}/api/health")
    try:
        import webview  # pywebview
    except ImportError:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{port}/")
        print("pywebview not installed — opened in your browser. `pip install pywebview` for a native window.")
        while True:
            time.sleep(3600)
    webview.create_window("Arcloop CAD", f"http://127.0.0.1:{port}/", width=1600, height=980)
    webview.start()


if __name__ == "__main__":
    main()
