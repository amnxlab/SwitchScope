"""SwitchScope Desktop Launcher (PyWebView).

Starts the FastAPI backend in a background thread, then opens a native
desktop window (Windows WebView2/Edge) pointed at the local app URL.

Usage:
    python desktop.py

Packaging (optional):
    pyinstaller --onefile --windowed --name SwitchScope desktop.py
"""
from __future__ import annotations

import argparse
import http.client
import os
import signal
import sys
import threading
import time
from pathlib import Path

import uvicorn
import webview


APP_PORT = int(os.getenv("SWITCHSCOPE_PORT", "8000"))
APP_HOST = os.getenv("SWITCHSCOPE_HOST", "127.0.0.1")


def _backend_root() -> Path:
    return Path(__file__).resolve().parent


def _wait_for_backend(host: str, port: int, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            conn = http.client.HTTPConnection(host, port, timeout=2)
            conn.request("GET", "/api/health")
            resp = conn.getresponse()
            if resp.status == 200:
                return True
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
        time.sleep(0.5)
    return False


def _run_backend(host: str, port: int) -> None:
    """Run uvicorn in a thread."""
    import asyncio

    from app.main import app

    # Use a dedicated event loop for the backend thread
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    config = uvicorn.Config(app, host=host, port=port, log_level="info", loop="asyncio")
    server = uvicorn.Server(config)
    loop.run_until_complete(server.serve())


def _stop_backend(window) -> None:
    """Called when the webview window is closing."""
    print("[SwitchScope] closing backend...")
    # Best-effort shutdown: uvicorn does not expose a clean threaded stop,
    # but the process exit will terminate the thread.
    os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=APP_PORT)
    parser.add_argument("--host", default=APP_HOST)
    parser.add_argument("--no-window", action="store_true", help="Start backend only (headless)")
    args = parser.parse_args()

    # Ensure backend is importable
    backend_root = _backend_root()
    sys.path.insert(0, str(backend_root))

    print(f"[SwitchScope] starting backend on {args.host}:{args.port}...")
    backend_thread = threading.Thread(
        target=_run_backend,
        args=(args.host, args.port),
        daemon=True,
    )
    backend_thread.start()

    if not _wait_for_backend(args.host, args.port):
        print("[SwitchScope] backend failed to start in time", file=sys.stderr)
        sys.exit(1)

    print("[SwitchScope] backend ready")

    if args.no_window:
        print(f"[SwitchScope] running headless — API at http://{args.host}:{args.port}")
        try:
            backend_thread.join()
        except KeyboardInterrupt:
            pass
        return

    url = f"http://{args.host}:{args.port}"
    print(f"[SwitchScope] opening desktop window -> {url}")

    # Handle Ctrl+C cleanly
    signal.signal(signal.SIGINT, lambda *_: os._exit(0))

    window = webview.create_window(
        title="SwitchScope — MV Switchgear Copilot",
        url=url,
        width=1440,
        height=900,
        min_size=(1024, 700),
        text_select=True,
    )
    window.events.closing += lambda: _stop_backend(window)
    webview.start(private_mode=False)


if __name__ == "__main__":
    main()
