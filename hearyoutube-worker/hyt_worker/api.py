"""Client for the AR backend's worker API (contract: docs/contracts.md, K-01)."""

from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

CHUNK = 8 * 1024 * 1024  # stays under the host nginx body limit (20 MB)


class ApiClient:
    def __init__(self, base: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.http = httpx.Client(
            timeout=httpx.Timeout(120, connect=20),
            headers={"X-Worker-Token": token, "User-Agent": "hyt-worker/0.1"},
        )

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        url = f"{self.base}/hyt/worker{path}"
        for attempt in range(5):
            try:
                r = self.http.request(method, url, **kw)
                if r.status_code < 500:
                    return r
                log.warning("%s %s -> %s", method, path, r.status_code)
            except httpx.TransportError as e:
                log.warning("%s %s failed: %s", method, path, e)
            time.sleep(5 * (attempt + 1))
        raise RuntimeError(f"backend unreachable: {method} {path}")

    def claim(self) -> dict | None:
        r = self._call("POST", "/claim")
        if r.status_code == 204:
            return None
        r.raise_for_status()
        return r.json()

    def progress(self, job_id: str, stage: str, message: str = "") -> None:
        try:
            self._call("POST", f"/jobs/{job_id}/progress", json={"stage": stage, "message": message[:500]})
        except Exception as e:  # noqa: BLE001 - progress is best effort
            log.warning("progress update failed: %s", e)

    def upload(self, job_id: str, path: Path, on_progress=None) -> dict:
        size = path.stat().st_size
        sha = hashlib.sha256()
        offset = 0
        with open(path, "rb") as f:
            while True:
                f.seek(offset)
                data = f.read(CHUNK)
                r = self._call(
                    "PUT", f"/jobs/{job_id}/files/{path.name}",
                    params={"offset": offset}, content=data,
                    headers={"Content-Type": "application/octet-stream"},
                )
                if r.status_code == 409:  # server holds a different amount: resume from there
                    offset = int(r.json()["size"])
                    log.info("resuming %s at %d", path.name, offset)
                    continue
                r.raise_for_status()
                offset += len(data)
                if on_progress:
                    on_progress(offset, size)
                if offset >= size:
                    break
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                sha.update(block)
        return {"size": size, "sha256": sha.hexdigest()}

    def complete(self, job_id: str, payload: dict) -> None:
        r = self._call("POST", f"/jobs/{job_id}/complete", json=payload)
        r.raise_for_status()

    def alert(self, subject: str, detail: str) -> None:
        """E-mail the site's admin (backend sends it; best effort, never raises)."""
        try:
            self._call("POST", "/alert", json={"subject": subject[:200], "detail": detail[:4000]})
        except Exception as e:  # noqa: BLE001
            log.warning("alert failed: %s", e)

    def fail(self, job_id: str, error: str, retryable: bool, retry_after: int | None = None,
             rate_limited: bool = False) -> None:
        body = {"error": error[:2000], "retryable": retryable, "rate_limited": rate_limited}
        if retry_after:
            body["retry_after"] = retry_after
        self._call("POST", f"/jobs/{job_id}/fail", json=body)
