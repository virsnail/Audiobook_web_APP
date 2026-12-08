"""Short-lived media tickets.

<audio>, <video>, <img> and iframes cannot send an Authorization header, so their URLs need some
credential. The 7-day login JWT must not be that credential: URLs end up in access logs, browser
history and Referer headers. A ticket is `<user_id>.<expiry>.<hmac>` signed with SECRET_KEY for one
scope; it only proves "this user, until then". Each endpoint still checks access to the book.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from typing import Optional

from app.config import settings

TICKET_TTL = timedelta(hours=24)
MEDIA_SCOPE = "media"  # every book file the user may open: chapter audio, covers, EPUB parts


def _sig(scope: str, user_id: str, exp: int) -> str:
    msg = f"{scope}|{user_id}|{exp}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:32]


def make_ticket(scope: str, user_id: uuid.UUID, now: Optional[datetime] = None) -> tuple[str, int]:
    exp = int(((now or datetime.utcnow()) + TICKET_TTL).timestamp())
    return f"{user_id}.{exp}.{_sig(scope, str(user_id), exp)}", exp


def read_ticket(ticket: str, scope: str, now: Optional[datetime] = None) -> Optional[uuid.UUID]:
    """The user id inside a valid, unexpired ticket for `scope`; None otherwise."""
    try:
        user_s, exp_s, sig = ticket.split(".")
        exp = int(exp_s)
        user_id = uuid.UUID(user_s)
    except ValueError:
        return None
    if exp < int((now or datetime.utcnow()).timestamp()):
        return None
    if not hmac.compare_digest(sig, _sig(scope, str(user_id), exp)):
        return None
    return user_id
