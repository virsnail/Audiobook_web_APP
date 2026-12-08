"""Keep the packages behind translation and Edge-TTS current (author's rule, 2026-12-09).

Called by main.cmd_run at the start of every job, before the job runs in a fresh interpreter
(so it uses what is now on disk):

  1. pip upgrades edge-tts, httpx, certifi and, eagerly, their own dependencies, taking only
     releases at least COOLDOWN days old (HYT_UPGRADE_COOLDOWN_DAYS, default 2; 0 = newest):
     a brand-new release that is broken or malicious is usually pulled within that time.
  2. selftest.py checks Edge-TTS (exact MP3 format the player needs) and Google translation.
  3. Failing self-test with the cooldown: the fix may be younger than it, so try the newest.
  4. Still failing and versions changed: put the previous versions back (rollback).
Never raises: a PyPI outage or a failed upgrade must not stop the job; it is reported instead.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

PACKAGES = ("edge-tts", "httpx", "certifi")
WATCH = ("edge-tts", "httpx", "httpcore", "certifi", "aiohttp")  # shown in the job's message


@dataclass
class Report:
    before: dict[str, str]
    after: dict[str, str] = field(default_factory=dict)
    selftest: dict = field(default_factory=dict)
    steps: list[str] = field(default_factory=list)
    alert: str = ""  # non-empty: something a person should know (sent by e-mail)

    @property
    def changes(self) -> dict[str, tuple[str | None, str | None]]:
        names = set(self.before) | set(self.after)
        return {n: (self.before.get(n), self.after.get(n)) for n in sorted(names)
                if self.before.get(n) != self.after.get(n)}

    def summary(self) -> str:
        ch = ", ".join(f"{n} {a or '-'}→{b or '-'}" for n, (a, b) in self.changes.items())
        ver = ", ".join(f"{n} {self.after.get(n)}" for n in WATCH if self.after.get(n))
        st = "self-test ok" if self.ok else "SELF-TEST FAILED"
        if any(s.startswith("rolled back") for s in self.steps):
            what, zh = "newer versions failed the self-test and were rolled back", "新版本自检失败，已回滚"
        elif ch:
            what, zh = "upgraded " + ch, "已升级"
        else:
            what, zh = "already current", "已是最新"
        return f"Packages: {what} ({ver}); {st}｜依赖{zh}，自检{'通过' if self.ok else '失败'}"

    @property
    def ok(self) -> bool:
        return bool(self.selftest) and not any(str(v).startswith("fail") for v in self.selftest.values())


def _pip(python: str, *args: str, env: dict, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run([python, "-m", "pip", "--disable-pip-version-check", *args],
                          capture_output=True, text=True, timeout=timeout, env=env)


def _versions(python: str, env: dict) -> dict[str, str]:
    r = _pip(python, "list", "--format", "json", env=env, timeout=120)
    return {d["name"].lower(): d["version"] for d in json.loads(r.stdout or "[]")}


def _selftest(python: str, env: dict) -> dict:
    try:
        r = subprocess.run([python, "-m", "hyt_worker.selftest"], capture_output=True, text=True,
                           timeout=300, env=env)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        return {"selftest": f"fail: could not run ({type(e).__name__}: {e})"}


def ensure_latest(root: Path, python: str = sys.executable, cooldown_days: int | None = None) -> Report:
    if cooldown_days is None:
        cooldown_days = int(os.environ.get("HYT_UPGRADE_COOLDOWN_DAYS", "2"))
    tmp = root / "tmp"
    tmp.mkdir(exist_ok=True)
    env = {**os.environ, "TMPDIR": str(tmp), "PIP_CACHE_DIR": str(tmp / "pip-cache")}  # NAS /tmp is tiny
    rep = Report(before={})
    try:
        rep.before = _versions(python, env)

        def upgrade(days: int) -> None:
            args = ["install", "-q", "--upgrade", "--upgrade-strategy", "eager", *PACKAGES]
            if days > 0:
                args[1:1] = ["--uploaded-prior-to", f"P{days}D"]
            r = _pip(python, *args, env=env)
            rep.steps.append(f"pip upgrade (cooldown {days} d): exit {r.returncode}")
            if r.returncode:
                log.warning("pip upgrade failed: %s", (r.stderr or r.stdout)[-800:])
            chk = _pip(python, "check", env=env, timeout=120)
            if chk.returncode:
                rep.steps.append("pip check: " + chk.stdout.strip()[-300:])

        upgrade(cooldown_days)
        rep.selftest = _selftest(python, env)
        if not rep.ok and cooldown_days > 0:
            upgrade(0)
            rep.selftest = _selftest(python, env)
            rep.steps.append("self-test failed: tried the newest releases")
        now = _versions(python, env)
        if not rep.ok and any(rep.before.get(n) != now.get(n) for n in rep.before):
            pins = [f"{n}=={v}" for n, v in rep.before.items() if now.get(n) not in (None, v)]
            r = _pip(python, "install", "-q", "--no-deps", *pins, env=env)
            rep.steps.append(f"rolled back {' '.join(pins)}: exit {r.returncode}")
            rep.selftest = _selftest(python, env)
        rep.after = _versions(python, env)
        if not rep.ok:
            rep.alert = ("Edge-TTS or translation fails its self-test even after trying the newest "
                         "packages and rolling back; jobs that need them will fail.\n")
        elif any("rolled back" in s for s in rep.steps):
            rep.alert = "A package upgrade broke the self-test and was rolled back; jobs continue.\n"
        if rep.alert:
            rep.alert += "\n".join(rep.steps) + "\nself-test: " + json.dumps(rep.selftest, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001 - never block the job on this
        rep.steps.append(f"upgrade check crashed: {type(e).__name__}: {e}")
        log.warning("upgrade check crashed: %s", e)
        rep.after = rep.after or rep.before
    line = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "changes": rep.changes,
            "ok": rep.ok, "steps": rep.steps, "selftest": rep.selftest}
    try:
        with open(root / "logs" / "upgrades.log", "a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass
    log.info("%s", rep.summary())
    return rep
