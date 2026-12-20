import logging
import re
import subprocess
import threading
import urllib.request
from pathlib import Path
from typing import Optional

import db

logger = logging.getLogger("teledrive")

CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
BIN_DIR = Path(__file__).resolve().parent / "bin"
CLOUDFLARED_EXE = BIN_DIR / "cloudflared.exe"
URL_REGEX = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
LHR_REGEX = re.compile(r"https://[a-zA-Z0-9.-]+\.lhr\.life")


class TunnelManager:
    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._alt_proc: Optional[subprocess.Popen] = None
        self.public_url: Optional[str] = None
        self.alt_url: Optional[str] = None
        self.status: str = "stopped"  # stopped | starting | running | error
        self.error: Optional[str] = None
        self._lock = threading.Lock()

    def ensure_binary(self) -> Path:
        BIN_DIR.mkdir(parents=True, exist_ok=True)
        if not CLOUDFLARED_EXE.exists():
            logger.info("Downloading cloudflared.exe for public client sharing...")
            urllib.request.urlretrieve(CLOUDFLARED_URL, CLOUDFLARED_EXE)
        return CLOUDFLARED_EXE

    def start(self, port: int = 8765) -> dict:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None and self.public_url:
                return self.get_status()

            self.stop_unlocked()
            self.status = "starting"
            self.error = None
            self.public_url = None

        try:
            exe = self.ensure_binary()
        except Exception as e:
            self.status = "error"
            self.error = f"Failed to download cloudflared: {e}"
            return self.get_status()

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [str(exe), "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=creation_flags,
        )
        with self._lock:
            self._proc = proc

        found_event = threading.Event()

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                m = URL_REGEX.search(line)
                if m and not self.public_url:
                    self.public_url = m.group(0)
                    self.status = "running"
                    logger.info("Public Pixieset tunnel active: %s", self.public_url)
                    found_event.set()
            if self.status == "starting":
                self.status = "error"
                self.error = "Tunnel exited before providing a public URL."
                found_event.set()

        threading.Thread(target=_reader, daemon=True).start()
        found_event.wait(timeout=20)
        if not self.public_url and self.status == "starting":
            self.status = "error"
            self.error = "Timed out waiting for Cloudflare public URL."
        return self.get_status()

    def start_alt(self, port: int = 8765) -> dict:
        with self._lock:
            if self._alt_proc is not None and self._alt_proc.poll() is None and self.alt_url:
                return {"alt_url": self.alt_url, "error": None}
            if self._alt_proc is not None:
                try:
                    self._alt_proc.terminate()
                except Exception:
                    pass
                self._alt_proc = None
            self.alt_url = None

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [
                "ssh",
                "-o", "StrictHostKeyChecking=no",
                "-o", "ServerAliveInterval=30",
                "-R", f"80:127.0.0.1:{port}",
                "nokey@localhost.run",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=creation_flags,
        )
        with self._lock:
            self._alt_proc = proc

        found_event = threading.Event()

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                m = LHR_REGEX.search(line)
                if m and not self.alt_url:
                    self.alt_url = m.group(0)
                    logger.info("Alternate mobile tunnel active: %s", self.alt_url)
                    found_event.set()
            found_event.set()

        threading.Thread(target=_reader, daemon=True).start()
        found_event.wait(timeout=15)
        if not self.alt_url:
            return {"alt_url": None, "error": "Could not start alternate mobile tunnel."}
        return {"alt_url": self.alt_url, "error": None}

    def stop_unlocked(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
        if self._alt_proc is not None:
            try:
                self._alt_proc.terminate()
            except Exception:
                pass
            self._alt_proc = None
        self.public_url = None
        self.alt_url = None
        self.status = "stopped"
        self.error = None

    def stop(self) -> dict:
        with self._lock:
            self.stop_unlocked()
        return self.get_status()

    def get_status(self) -> dict:
        if self._proc is not None and self._proc.poll() is not None:
            self.status = "stopped"
            self.public_url = None
        return {
            "status": self.status,
            "public_url": self.public_url,
            "alt_url": self.alt_url,
            "error": self.error,
        }


tunnel_manager = TunnelManager()
