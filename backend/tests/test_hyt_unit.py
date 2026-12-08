"""HearYoutube backend unit tests. Run inside the backend container:  python -m pytest -q tests"""
import json

import pytest
from fastapi import HTTPException

from app.routers.hyt import _validate_package, parse_video_id


@pytest.mark.parametrize("url,vid", [
    ("https://www.youtube.com/watch?v=RYn8d5hmKgw", "RYn8d5hmKgw"),
    ("https://youtube.com/watch?feature=share&v=RYn8d5hmKgw&t=10", "RYn8d5hmKgw"),
    ("https://youtu.be/RYn8d5hmKgw?si=abc", "RYn8d5hmKgw"),
    ("https://m.youtube.com/shorts/RYn8d5hmKgw", "RYn8d5hmKgw"),
    ("https://www.youtube.com/live/RYn8d5hmKgw", "RYn8d5hmKgw"),
    ("https://example.com/watch?v=RYn8d5hmKgw", None),
    ("https://www.youtube.com/@TheDiaryOfACEO/videos", None),
    ("javascript:alert(1)", None),
])
def test_parse_video_id(url, vid):
    assert parse_video_id(url) == vid


def _write(tmp_path, pkg):
    p = tmp_path / "segments.json"
    p.write_text(json.dumps(pkg))
    return str(p)


def test_valid_package(tmp_path):
    pkg = {"schema": 1, "segments": [{"i": 0, "start": 0, "end": 2}, {"i": 1, "start": 2, "end": 5}]}
    assert _validate_package(_write(tmp_path, pkg))["segments"][1]["end"] == 5


@pytest.mark.parametrize("segs", [
    [],
    [{"i": 0, "start": 3, "end": 2}],                                   # empty / reversed
    [{"i": 0, "start": 0, "end": 4}, {"i": 1, "start": 3, "end": 6}],    # overlap
    [{"i": 0, "start": "0", "end": 4}],                                  # not a number
])
def test_invalid_package(tmp_path, segs):
    with pytest.raises(HTTPException):
        _validate_package(_write(tmp_path, {"schema": 1, "segments": segs}))


def test_media_ticket_scoped_to_book_and_time():
    import uuid
    from datetime import datetime, timedelta
    from app.routers.hyt import check_ticket, make_ticket

    book, other, user = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 8, 12, 0, 0)
    ticket, _ = make_ticket(book, user, now)
    assert check_ticket(ticket, book, now) == user
    for bad_book, when in [(other, now), (book, now + timedelta(hours=25))]:
        with pytest.raises(HTTPException):
            check_ticket(ticket, bad_book, when)
    forged = ticket[:-1] + ("0" if ticket[-1] != "0" else "1")
    with pytest.raises(HTTPException):
        check_ticket(forged, book, now)


def test_general_media_ticket_scope_and_expiry():
    import uuid
    from datetime import datetime, timedelta
    from app.utils.media_ticket import MEDIA_SCOPE, make_ticket, read_ticket

    user = uuid.uuid4()
    now = datetime(2026, 12, 8, 12, 0, 0)
    ticket, _ = make_ticket(MEDIA_SCOPE, user, now)
    assert read_ticket(ticket, MEDIA_SCOPE, now) == user
    assert read_ticket(ticket, "hyt-media|x", now) is None          # other scope
    assert read_ticket(ticket, MEDIA_SCOPE, now + timedelta(hours=25)) is None  # expired
    assert read_ticket("not.a.ticket", MEDIA_SCOPE, now) is None
    assert read_ticket("garbage", MEDIA_SCOPE, now) is None


def test_legacy_url_token_is_honoured_only_before_the_cut_off(monkeypatch):
    from datetime import date, datetime, timezone
    from app.config import settings
    from app.utils.deps import legacy_url_token
    monkeypatch.setattr(settings, "LEGACY_URL_TOKEN_UNTIL", date(2026, 12, 22))
    before = datetime(2026, 12, 21, 23, 59, tzinfo=timezone.utc)
    after = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
    assert legacy_url_token("jwt", before) == "jwt"
    assert legacy_url_token("jwt", after) is None
    assert legacy_url_token(None, before) is None
    assert legacy_url_token("", before) is None


def test_from_header_always_carries_an_address(monkeypatch):
    from app.utils import email
    monkeypatch.setattr(email.settings, "SMTP_USER", "sender@example.com")
    monkeypatch.setattr(email.settings, "SMTP_FROM", "AudioBook Reader APP")  # a name, as on the server
    assert email.from_header() == "AudioBook Reader APP <sender@example.com>"
    monkeypatch.setattr(email.settings, "SMTP_FROM", "noreply@example.com")
    assert email.from_header().endswith("<noreply@example.com>")


@pytest.mark.asyncio
async def test_alerts_go_to_alert_email_and_repeats_are_suppressed(monkeypatch):
    from app.utils import alerts
    sent = []

    async def fake_send(to, subject, body, is_html=False):
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(alerts, "send_email", fake_send)
    monkeypatch.setattr(alerts, "_last_sent", {})
    monkeypatch.setattr(alerts.settings, "ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setattr(alerts.settings, "ALERT_EMAIL", "")
    assert await alerts.send_alert("job failed: X", "Reason: no English captions")
    assert sent[0][0] == "admin@example.com" and "job failed: X" in sent[0][1] and "no English captions" in sent[0][2]
    assert not await alerts.send_alert("job failed: X", "again")  # same subject within QUIET_HOURS
    monkeypatch.setattr(alerts.settings, "ALERT_EMAIL", "ops@example.com")
    assert await alerts.send_alert("job failed: Y", "other")
    assert sent[-1][0] == "ops@example.com" and len(sent) == 2
    assert await alerts.send_alert("job failed: X", "forced", dedupe=False)  # the ops runner's CLI path


@pytest.mark.asyncio
async def test_final_job_failure_sends_an_alert_with_the_reason(monkeypatch):
    import uuid
    from datetime import datetime
    from app.routers import hyt
    calls = []
    monkeypatch.setattr(hyt, "alert_later", lambda subject, body: calls.append((subject, body)))

    class Db:
        async def get(self, model, key):
            return None

    job = hyt.HytJob(id=uuid.uuid4(), url="https://youtu.be/abcdefghijk", video_id="abcdefghijk",
                     book_id=uuid.uuid4(), attempts=3, created_at=datetime(2026, 12, 9, 1, 2))
    await hyt._mark_failed(Db(), job, "Quality check failed｜质检不通过: English audio is missing")
    assert job.status == "failed"
    subject, body = calls[0]
    assert "abcdefghijk" in subject and "English audio is missing" in body and "3/3" in body


def test_queue_watchdog_alerts_reminds_and_closes():
    from datetime import datetime, timedelta
    from app.utils.hyt_watch import decide
    t0 = datetime(2026, 12, 10, 0, 0)
    queued = {"url": "u1", "status": "queued", "created_at": t0, "not_before": None, "heartbeat_at": None}
    done = {"url": "u0", "status": "done", "created_at": t0 - timedelta(days=1), "not_before": None,
            "heartbeat_at": t0 - timedelta(hours=20)}
    st, mail = decide([queued, done], {}, t0 + timedelta(hours=1, minutes=59))
    assert mail is None and st == {"alerting": False}  # under 2 h: quiet
    st, mail = decide([queued, done], st, t0 + timedelta(hours=2, minutes=1))
    assert st["alerting"] and "stuck" in mail[0] and "u1" in mail[1] and "2.0 h" in mail[1]
    st2, mail = decide([queued, done], st, t0 + timedelta(hours=10))
    assert mail is None and st2 == st  # no repeat within a day
    st3, mail = decide([queued, done], st, t0 + timedelta(hours=26, minutes=2))
    assert "reminder" in mail[0] and st3["last_sent"] != st["last_sent"]
    picked = {**queued, "status": "processing", "heartbeat_at": t0 + timedelta(hours=27)}
    st4, mail = decide([picked, done], st3, t0 + timedelta(hours=27, minutes=5))
    assert mail[0].startswith("Recovered") and st4 == {"alerting": False}


def test_queue_watchdog_ignores_back_off_and_catches_a_dead_processing_job():
    from datetime import datetime, timedelta
    from app.utils.hyt_watch import decide
    now = datetime(2026, 12, 10, 12, 0)
    backoff = {"url": "rl", "status": "queued", "created_at": now - timedelta(hours=5),
               "not_before": now + timedelta(hours=1), "heartbeat_at": now - timedelta(hours=5)}
    retry_due = {"url": "r", "status": "queued", "created_at": now - timedelta(hours=9),
                 "not_before": now - timedelta(minutes=30), "heartbeat_at": now - timedelta(hours=1)}
    assert decide([backoff, retry_due], {}, now)[1] is None  # waiting by design / only 30 min due
    dead = {"url": "d", "status": "processing", "created_at": now - timedelta(hours=4), "not_before": None,
            "heartbeat_at": now - timedelta(hours=2, minutes=31)}
    st, mail = decide([dead], {}, now)
    assert st["alerting"] and "(processing)" in mail[1]
