"""Resource guardrails and polite HTTP rate limiter for ESG-Screen."""
from __future__ import annotations

import random
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import requests

MIN_FREE_DISK_GB = 50.0
MIN_FREE_RAM_GB = 8.0


def get_free_disk_gb(path: str | Path = "/") -> float:
    usage = shutil.disk_usage(str(path))
    return usage.free / (1024**3)


def get_available_ram_gb() -> float:
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return 999.0
    for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2:
                return int(parts[1]) / (1024**2)
    return 999.0


def check_capacity(
    disk_path: str | Path = "/",
    min_disk_gb: float = MIN_FREE_DISK_GB,
    min_ram_gb: float = MIN_FREE_RAM_GB,
) -> dict[str, Any]:
    """Return capacity snapshot and raise RuntimeError if hard floor violated."""
    free_disk = get_free_disk_gb(disk_path)
    free_ram = get_available_ram_gb()
    ok = (free_disk >= min_disk_gb) and (free_ram >= min_ram_gb)
    info = {
        "ok": ok,
        "free_disk_gb": round(free_disk, 2),
        "free_ram_gb": round(free_ram, 2),
        "min_disk_gb": min_disk_gb,
        "min_ram_gb": min_ram_gb,
    }
    if not ok:
        raise RuntimeError(
            f"Capacity floor violated: disk={free_disk:.1f} GB (min {min_disk_gb}), "
            f"ram={free_ram:.1f} GB (min {min_ram_gb})"
        )
    return info


class PoliteRateLimiter:
    """Thread-safe jittered per-host rate limiter with exponential backoff."""

    def __init__(
        self,
        min_interval_sec: float = 0.8,
        jitter_sec: float = 0.25,
        user_agent: str = "ESG-Screen/0.1 (research-audit; local-pilot)",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.min_interval_sec = min_interval_sec
        self.jitter_sec = jitter_sec
        self.user_agent = user_agent
        self._lock = threading.Lock()
        self._last_request_ts = 0.0
        self.session = requests.Session()
        headers = {"User-Agent": user_agent}
        if extra_headers:
            headers.update(extra_headers)
        self.session.headers.update(headers)

    def _wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self.min_interval_sec + random.uniform(0.0, self.jitter_sec)
            wait_for = (self._last_request_ts + delay) - now
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_request_ts = time.monotonic()

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: int = 30,
        max_retries: int = 3,
    ) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(max_retries):
            self._wait()
            try:
                resp = self.session.get(url, params=params, timeout=timeout)
                if resp.status_code in {429, 500, 502, 503, 504}:
                    backoff = (2**attempt) + random.uniform(0.2, 0.6)
                    time.sleep(backoff)
                    last_exc = requests.HTTPError(
                        f"HTTP {resp.status_code} for {url}", response=resp
                    )
                    continue
                resp.raise_for_status()
                return resp
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < max_retries - 1:
                    time.sleep((2**attempt) + random.uniform(0.2, 0.5))
        assert last_exc is not None
        raise last_exc
