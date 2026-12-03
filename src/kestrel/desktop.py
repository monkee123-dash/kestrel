"""Kestrel as a desktop app: the local server plus its own window.

The server runs on 127.0.0.1 in a background thread, exactly as ``kestrel serve`` does.
The interface opens in a native window when pywebview is installed (the packaged app
always has it on Windows and macOS), and in the default browser otherwise. Closing the
window stops the server.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from contextlib import closing
from typing import Any

import httpx

from kestrel import __version__

DEFAULT_PORT = 8417
START_TIMEOUT = 20.0


def port_free(port: int) -> bool:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def running_kestrel(port: int) -> bool:
    """True if a Kestrel server already answers on this port (say, a second launch)."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.5)
        return r.status_code == 200 and "version" in r.json()
    except (httpx.HTTPError, ValueError):
        return False


def pick_port(preferred: int = DEFAULT_PORT) -> tuple[int, bool]:
    """Return (port, already_running). Prefers ``preferred`` so bookmarks keep working."""
    if port_free(preferred):
        return preferred, False
    if running_kestrel(preferred):
        return preferred, True
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1]), False


class Server:
    """uvicorn in a background thread, with a clean stop."""

    def __init__(self, port: int) -> None:
        import uvicorn

        from kestrel.api import create_app

        config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="kestrel-server", daemon=True)
        self.url = f"http://127.0.0.1:{port}"

    def start(self, timeout: float = START_TIMEOUT) -> None:
        self._thread.start()
        deadline = time.monotonic() + timeout
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("Kestrel's local server didn't start.")
            time.sleep(0.05)

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


def _webview() -> Any | None:
    try:
        import webview  # type: ignore[import-not-found,unused-ignore]
    except Exception:  # noqa: BLE001 - any import failure means "use the browser"
        return None
    return webview


def self_check(port: int | None = None) -> int:
    """Start the server, ask it for its health, stop. Used to smoke-test packaged builds."""
    port = port or pick_port(DEFAULT_PORT + 1)[0]
    server = Server(port)
    server.start()
    try:
        r = httpx.get(f"{server.url}/api/health", timeout=5)
        page = httpx.get(server.url, timeout=5)
        ok = r.status_code == 200 and r.json().get("version") == __version__ and '<div id="root">' in page.text
    finally:
        server.stop()
    print(f"Kestrel {__version__} self-check {'passed' if ok else 'FAILED'} on {server.url}")
    return 0 if ok else 1


def run(port: int = DEFAULT_PORT, window: bool = True) -> int:
    port, already = pick_port(port)
    url = f"http://127.0.0.1:{port}"
    webview = _webview() if window else None

    if already:
        # A second launch shouldn't start a second server; just show the one running.
        if webview:
            webview.create_window("Kestrel", url, width=1240, height=860, min_size=(380, 560))
            webview.start()
        else:
            webbrowser.open(url)
        return 0

    server = Server(port)
    server.start()
    try:
        if webview:
            webview.create_window("Kestrel", url, width=1240, height=860, min_size=(380, 560))
            webview.start()  # blocks until the window closes
        else:
            print(f"Kestrel {__version__} is running at {url}")
            print("Keep this window open while you use it. Close it, or press Ctrl+C, to stop Kestrel.")
            webbrowser.open(url)
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


def _quiet_streams() -> None:
    """A windowed app on Windows or macOS has no console, so sys.stdout and sys.stderr
    are None and anything that writes to them (uvicorn's logging included) would crash.
    Send them to a log file in the data folder instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from kestrel.config import data_dir

    try:
        home = data_dir()
        home.mkdir(parents=True, exist_ok=True)
        log = open(home / "kestrel-app.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives for the process
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def main(argv: list[str] | None = None) -> int:
    """Entry point for the packaged app and ``kestrel-app``."""
    _quiet_streams()
    args = sys.argv[1:] if argv is None else argv
    if "--version" in args:
        print(__version__)
        return 0
    if "--self-check" in args:
        return self_check()
    return run(window="--browser" not in args)


if __name__ == "__main__":
    raise SystemExit(main())
