"""Failure alerts by e-mail (author's rule Q20, 2026-12-09: "失败就给我发邮件，写明失败的原因").

Sent to ALERT_EMAIL (or ADMIN_EMAIL) through the site's SMTP settings. Used for:
  - a HearYoutube job that finally failed (routers/hyt.py::_mark_failed),
  - problems the home worker reports (POST /api/hyt/worker/alert),
  - a failed scheduled task on the server (ops/run_due.sh runs this module, see main()).
The same subject is sent at most once per QUIET_HOURS, so a repeating fault cannot flood the inbox.

  docker exec -i audiobook_backend python -m app.utils.alerts "subject" < body.txt
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from datetime import datetime, timezone

from app.config import settings
from app.utils.email import send_email

logger = logging.getLogger(__name__)

QUIET_HOURS = 6
_last_sent: dict[str, float] = {}
_tasks: set[asyncio.Task] = set()


def recipient() -> str:
    return settings.ALERT_EMAIL or settings.ADMIN_EMAIL


async def send_alert(subject: str, body: str, dedupe: bool = True) -> bool:
    """Send now; False when not configured, suppressed as a repeat, or SMTP failed."""
    to = recipient()
    if not to:
        logger.warning("alert not sent (no ALERT_EMAIL/ADMIN_EMAIL): %s", subject)
        return False
    now = time.monotonic()
    if dedupe and now - _last_sent.get(subject, -1e9) < QUIET_HOURS * 3600:
        logger.info("alert suppressed as a repeat within %s h: %s", QUIET_HOURS, subject)
        return False
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ok = await send_email(to, f"[{settings.APP_NAME} alert] {subject}", f"{body.rstrip()}\n\n— {stamp}")
    if ok:
        _last_sent[subject] = now
    logger.warning("alert %s: %s", "sent" if ok else "NOT sent", subject)
    return ok


def alert_later(subject: str, body: str) -> None:
    """Fire and forget from a request handler (the response does not wait for SMTP)."""
    task = asyncio.get_running_loop().create_task(send_alert(subject, body))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: python -m app.utils.alerts SUBJECT < body", file=sys.stderr)
        return 2
    ok = asyncio.run(send_alert(sys.argv[1], sys.stdin.read(), dedupe=False))
    print("sent" if ok else "NOT sent (see log)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
