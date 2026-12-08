"""Queue watchdog (author's rule Q24, 2026-12-09): if a HearYoutube job has waited more than
STUCK_AFTER without the home worker picking it up, e-mail the admin; remind once a day while it
lasts; e-mail again when the queue moves (so every alert is closed).

A failed job already sends its own e-mail (routers/hyt.py::_mark_failed); this covers the case
where nothing fails because nothing runs: the NAS is off, its cron stopped, its network is down.

Run every 10 minutes by ops/watch_hyt_queue.sh, which keeps the state between runs:
  docker exec -i audiobook_backend python -m app.utils.hyt_watch < state.json
The last stdout line is the new state (JSON).
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta
from typing import Optional

STUCK_AFTER = timedelta(hours=2)
REMIND_EVERY = timedelta(hours=24)
STALE_AFTER = timedelta(minutes=30)  # same as routers/hyt.py: a silent processing job is re-queued


def waiting_since(job: dict, now: datetime) -> Optional[datetime]:
    """When the job became ready for the worker and nobody has worked on it since; None if it
    is not waiting (done, failed, held back on purpose, or being worked on)."""
    if job["status"] == "queued":
        nb = job.get("not_before")
        if nb and nb > now:
            return None  # deliberate back-off (retry or rate limit)
        return max(t for t in (job.get("created_at"), nb) if t)
    if job["status"] == "processing":
        hb = job.get("heartbeat_at") or job.get("created_at")
        return hb + STALE_AFTER if hb and now - hb > STALE_AFTER else None
    return None


def decide(jobs: list[dict], state: dict, now: datetime) -> tuple[dict, Optional[tuple[str, str]]]:
    """(new state, e-mail to send or None)."""
    stuck = [(j, w) for j in jobs if (w := waiting_since(j, now)) and now - w >= STUCK_AFTER]
    last_contact = max((j["heartbeat_at"] for j in jobs if j.get("heartbeat_at")), default=None)
    contact = f"{last_contact:%Y-%m-%d %H:%M} UTC" if last_contact else "never"
    if stuck:
        lines = "\n".join(f"- {j['url']}  waiting {(now - w).total_seconds() / 3600:.1f} h  ({j['status']})"
                          for j, w in sorted(stuck, key=lambda x: x[1]))
        body = (f"{len(stuck)} HearYoutube job(s) have waited more than {STUCK_AFTER.seconds // 3600} h "
                f"and the home worker has not picked them up.｜有任务排队超过 2 小时无人处理。\n\n{lines}\n\n"
                f"Last report from the home worker｜家中工作机最后一次汇报: {contact}\n\n"
                "Likely causes｜可能原因: the NAS is off or asleep, its cron job stopped, or it has no network.\n"
                "Check｜检查: is the NAS on? `crontab -l | grep hearyoutube` on the NAS; "
                "logs/worker.log there. Nothing is lost: the jobs run as soon as the worker is back.")
        last = state.get("last_sent")
        if not state.get("alerting"):
            return ({"alerting": True, "since": now.isoformat(), "last_sent": now.isoformat()},
                    ("HearYoutube queue stuck: home worker not picking up jobs", body))
        if last and now - datetime.fromisoformat(last) >= REMIND_EVERY:
            return ({**state, "last_sent": now.isoformat()},
                    ("Still stuck: HearYoutube queue (reminder)", body))
        return state, None
    if state.get("alerting"):
        since = state.get("since", "?")[:16].replace("T", " ")
        return ({"alerting": False}, ("Recovered: HearYoutube queue is moving again",
                f"The home worker is picking up jobs again (stuck since {since} UTC).｜队列已恢复。\n"
                f"Last report from the home worker｜最后一次汇报: {contact}"))
    return {"alerting": False}, None


async def _jobs() -> list[dict]:
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.models.hyt import HytJob

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(HytJob))).scalars().all()
        return [{"url": r.url, "status": r.status, "created_at": r.created_at, "not_before": r.not_before,
                 "heartbeat_at": r.heartbeat_at} for r in rows]


def main() -> int:
    import logging
    logging.disable(logging.INFO)  # keep stdout clean: the last line must be the state
    from app.utils.alerts import send_alert

    raw = sys.stdin.read().strip()
    state = json.loads(raw) if raw else {}
    now = datetime.utcnow()
    new_state, mail = decide(asyncio.run(_jobs()), state, now)
    if mail:
        sent = asyncio.run(send_alert(mail[0], mail[1], dedupe=False))
        print(f"{'SENT' if sent else 'NOT SENT'}: {mail[0]}", file=sys.stderr)
        if not sent:
            new_state = state  # try again next run
    print(json.dumps(new_state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
