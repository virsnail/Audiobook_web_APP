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
