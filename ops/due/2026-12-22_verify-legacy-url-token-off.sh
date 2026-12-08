# Q15 (approved 2026-12-09): from 2026-12-22 (UTC) the backend ignores the login JWT in media URLs
# (?token=). The switch is LEGACY_URL_TOKEN_UNTIL in backend/app/config.py and needs no deploy;
# this task proves it happened, on the real server, and that media tickets still work.
set -u
. "$APP/ops/due_lib.sh"
server_tests now || echo "CHECK server tests not all green (reported, not caused by this check)"
sudo docker exec -i audiobook_backend python - <<'PY'
import asyncio, json, urllib.request, urllib.error
from datetime import timedelta
from sqlalchemy import select
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.book import Book
from app.utils.security import create_access_token

async def pick():  # any ready audiobook and its owner (HearYoutube books have no chapters)
    async with AsyncSessionLocal() as db:
        b = (await db.execute(select(Book).where(Book.processing_status == "ready", Book.book_type != "hyt")
                              .limit(1))).scalar_one_or_none()
        return (str(b.owner_id), str(b.id)) if b else (None, None)

def status(path, headers=None):
    try:
        return urllib.request.urlopen(urllib.request.Request("http://localhost:8000" + path, headers=headers or {}), timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code

def get_json(path, jwt):
    return json.loads(urllib.request.urlopen(urllib.request.Request(
        "http://localhost:8000" + path, headers={"Authorization": "Bearer " + jwt}), timeout=10).read())

print(f"CHECK cut-off setting: {settings.LEGACY_URL_TOKEN_UNTIL}")
uid, book = asyncio.run(pick())
ok = False
if not book:
    print("CHECK no ready audiobook to test with")
else:
    jwt = create_access_token(uid, timedelta(minutes=5))
    ticket = get_json("/auth/media-ticket", jwt)["ticket"]
    ch = get_json(f"/books/{book}/manifest", jwt)["chapters"][0]["id"]
    audio = f"/books/{book}/chapters/{ch}/audio"
    legacy, tick = status(f"{audio}?token={jwt}", {"Range": "bytes=0-0"}), status(f"{audio}?t={ticket}", {"Range": "bytes=0-0"})
    print(f"CHECK chapter audio with ?token= -> {legacy} (want 401); with ticket ?t= -> {tick} (want 200/206)")
    ok = legacy == 401 and tick in (200, 206)
print("RESULT legacy ?token= is " + ("OFF as planned, tickets work" if ok else "NOT confirmed off, or tickets broken - investigate"))
print("RESULT next: remove the dead legacy code (backend backlog G-03)")
raise SystemExit(0 if ok else 1)
PY
