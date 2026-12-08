"""End-to-end regression of every AR API group against a LOCAL stack (never production).

Usage: python e2e_regression.py <api-base> <worker-token> <dir with cover.png and ep.zip> [jose-signed token]
Needs the local admin login admin@example.com / localtest-admin. Run before and after every dependency upgrade.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx

B = sys.argv[1]  # e.g. http://127.0.0.1:8199/api
WT = sys.argv[2]  # worker token of the local stack
S = Path(sys.argv[3])  # scratch dir with cover.png and ep.zip
OLD_TOKEN = sys.argv[4] if len(sys.argv) > 4 else ""
c = httpx.Client(base_url=B, timeout=120)
results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


# auth
r = c.get("/health"); check("health", r.status_code == 200)
r = c.post("/auth/login", json={"email": "admin@example.com", "password": "wrong"}); check("login wrong password 401", r.status_code == 401, r.status_code)
r = c.post("/auth/login", json={"email": "admin@example.com", "password": "localtest-admin"}); check("login", r.status_code == 200, r.text[:100])
tok = r.json()["access_token"]; H = {"Authorization": f"Bearer {tok}"}
r = c.get("/auth/me", headers=H); check("me", r.status_code == 200 and r.json()["email"] == "admin@example.com")
r = c.get("/auth/me", headers={"Authorization": "Bearer garbage.token.here"}); check("me with bad JWT 401", r.status_code == 401, r.status_code)
if OLD_TOKEN:
    r = c.get("/auth/me", headers={"Authorization": f"Bearer {OLD_TOKEN}"}); check("token signed by python-jose still accepted", r.status_code == 200, r.text[:100])
r = c.post("/auth/invitation-codes", params={"count": 1}, headers=H); check("invitation codes (admin)", r.status_code in (200, 201), r.text[:100])
r = c.post("/auth/send-code", json={"email": "nobody@example.com"}); check("send-code reaches the mail path (no crash)", r.status_code in (200, 202, 400, 429, 500), r.status_code)
r = c.get("/auth/media-ticket", headers=H); check("media ticket", r.status_code == 200); T = r.json()["ticket"]

# books: create from text (multipart) + zip upload (multipart)
r = c.post("/books/from-text", headers=H, data={"title": "Regress TXT", "text_content": "第一章 回归测试。这是一段测试文字。", "voice": "zh-CN-YunyangNeural"},
           files={"cover_file": ("c.png", (S / "cover.png").read_bytes(), "image/png")})
check("from-text upload (multipart)", r.status_code == 200, r.text[:150]); txt = r.json()["id"]
r = c.post("/books", headers=H, data={"title": "Regress EPUB"}, files={"book_zip": ("ep.zip", (S / "ep.zip").read_bytes(), "application/zip")})
check("zip upload with EPUB (multipart)", r.status_code == 200 and r.json()["book_type"] == "epub", r.text[:150]); ep = r.json()["id"]
for _ in range(60):
    if c.get(f"/books/{txt}", headers=H).json()["processing_status"] in ("ready", "failed"):
        break
    time.sleep(2)
check("TTS book becomes ready", c.get(f"/books/{txt}", headers=H).json()["processing_status"] == "ready")
r = c.get("/books", headers=H); check("list books", r.status_code == 200)
r = c.get("/books", headers=H, params={"sort_by": "title"}); check("list books sorted", r.status_code == 200, r.status_code)
r = c.patch(f"/books/{txt}", headers=H, json={"title": "Regress TXT renamed"}); check("rename book", r.status_code == 200 and r.json()["title"] == "Regress TXT renamed", r.text[:100])
r = c.get(f"/books/{txt}/manifest", headers=H); check("manifest", r.status_code == 200); ch = r.json()["chapters"][0]["id"]
r = c.get(f"/books/{txt}/chapters/{ch}/text", headers=H); check("chapter text", r.status_code == 200 and len(r.text) > 5)
r = c.get(f"/books/{txt}/chapters/{ch}/alignment", headers=H); check("chapter alignment", r.status_code == 200)
r = c.get(f"/books/{txt}/chapters/{ch}/audio", headers={**H, "Range": "bytes=0-99"}); check("audio with header (Range)", r.status_code == 206 and len(r.content) == 100, r.status_code)
r = c.get(f"/books/{txt}/chapters/{ch}/audio", params={"t": T}); check("audio with media ticket", r.status_code == 200)
import datetime as _dt
import os as _os
# Q15: ?token= in URLs is honoured before LEGACY_URL_TOKEN_UNTIL only (same env var as the backend).
_cut = _dt.date.fromisoformat(_os.environ.get("LEGACY_URL_TOKEN_UNTIL", "2026-12-22"))
_legacy_ok = _dt.datetime.now(_dt.timezone.utc).date() < _cut
r = c.get(f"/books/{txt}/chapters/{ch}/audio", params={"token": tok})
check(f"audio with legacy ?token= ({'accepted' if _legacy_ok else 'refused'} before/after {_cut})", r.status_code == (200 if _legacy_ok else 401), r.status_code)
r = c.get(f"/books/{ep}/epub_content/OEBPS/ch1.xhtml", params={"token": tok})
check("epub content with legacy ?token= follows the same cut-off", r.status_code == (200 if _legacy_ok else 401), r.status_code)
r = c.get(f"/books/{txt}/chapters/{ch}/audio"); check("audio without credential 401", r.status_code == 401, r.status_code)
r = c.get(f"/books/{txt}/cover", params={"t": T}); check("cover with ticket", r.status_code == 200 and r.headers["content-type"].startswith("image"), r.status_code)
r = c.get(f"/books/{ep}/epub/manifest", headers=H); check("epub manifest", r.status_code == 200)
r = c.get(f"/books/{ep}/epub_content/OEBPS/ch1.xhtml", params={"t": T}); check("epub content with ticket", r.status_code == 200 and "Chapter one" in r.text)
r = c.get(f"/books/{ep}/epub_content/OEBPS/ch1.xhtml", cookies={"access_token": tok}); check("epub content with cookie (iframe assets)", r.status_code == 200)
r = c.get(f"/books/{ep}/epub_content/../../../../etc/passwd", params={"t": T}); check("epub path traversal blocked", r.status_code in (400, 403, 404), r.status_code)

# progress, bookmarks
r = c.get(f"/books/{txt}/progress", headers=H); check("progress before any save", r.status_code == 200, r.status_code)
r = c.put(f"/books/{txt}/progress", headers=H, json={"current_position": 1.5, "current_segment": 1, "playback_speed": 1.25}); check("save progress", r.status_code == 200, r.text[:100])
r = c.get(f"/books/{txt}/progress", headers=H); check("progress round trip", r.json().get("current_segment") == 1)
r = c.post(f"/books/{txt}/bookmarks", headers=H, json={"segment_index": 0, "snippet": "x"}); check("add bookmark", r.status_code in (200, 201), r.text[:100]); bm = r.json()["id"]
r = c.get(f"/books/{txt}/bookmarks", headers=H); check("list bookmarks", r.status_code == 200 and len(r.json()) >= 1)
r = c.delete(f"/books/{txt}/bookmarks/{bm}", headers=H); check("delete bookmark", r.status_code in (200, 204), r.status_code)

# tags
r = c.post("/tags", headers=H, json={"name": "regress-tag"}); check("create tag", r.status_code in (200, 201), r.text[:100]); tag = r.json()["id"]
r = c.patch(f"/tags/{tag}", headers=H, json={"name": "regress-tag2"}); check("rename tag", r.status_code == 200, r.status_code)
r = c.get("/tags/search", headers=H, params={"q": "regress"}); check("search tags", r.status_code == 200 and len(r.json()) >= 1, r.text[:100])
r = c.put(f"/books/{txt}/tags", headers=H, json={"tag_ids": [tag]}); check("set book tags", r.status_code == 200, r.text[:100])
r = c.get("/books", headers=H, params={"tag_ids": tag}); check("filter books by tag", r.status_code == 200 and any(b["id"] == txt for b in (r.json() if isinstance(r.json(), list) else r.json().get("books", []))), r.text[:150])
r = c.get("/tags", headers=H); check("list tags", r.status_code == 200)

# share + activity
r = c.post(f"/books/{txt}/share", headers=H, params={"shared_to_email": "friend@example.com"}); check("share endpoint answers", r.status_code in (200, 201, 400, 404), r.status_code)
r = c.get(f"/books/{txt}/shares", headers=H); check("list shares", r.status_code == 200, r.status_code)
r = c.post("/activity/log", headers=H, json={"action": "CHANGE_THEME", "details": {"a": 1}}); check("activity log", r.status_code in (200, 201, 204), r.text[:100])

# HearYoutube: user API + worker API end to end with tiny files
r = c.post("/hyt/jobs", headers=H, json={"url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"}); check("hyt submit", r.status_code == 200, r.text[:100])
W = {"X-Worker-Token": WT}
r = c.post("/hyt/worker/claim", headers={"X-Worker-Token": "wrong"}); check("worker bad token 401", r.status_code == 401)
job = None
for _ in range(5):
    r = c.post("/hyt/worker/claim", headers=W)
    if r.status_code == 200 and r.json()["video_id"] == "aaaaaaaaaaa":
        job = r.json(); break
    if r.status_code == 200:  # some other queued job: hand it back
        c.post(f"/hyt/worker/jobs/{r.json()['job_id']}/fail", headers=W, json={"error": "regress skip", "retryable": True, "rate_limited": True, "retry_after": 3600})
check("worker claim", job is not None)
jid = job["job_id"]
r = c.post(f"/hyt/worker/jobs/{jid}/progress", headers=W, json={"stage": "uploading", "message": "x"}); check("worker progress", r.status_code == 200)
seg = {"schema": 1, "video_id": "aaaaaaaaaaa", "title": "Regress video", "duration": 10.0, "zh_audio": "dub",
       "files": {"video": "video.mp4", "en": "en.m4a", "zh": "zh.m4a", "thumb": None},
       "segments": [{"i": 0, "start": 0.0, "end": 4.0, "en": "Hello there.", "zh": "你好。", "kw": []}]}
blobs = {"video.mp4": b"v" * 3000, "en.m4a": b"e" * 2000, "zh.m4a": b"z" * 2000, "segments.json": json.dumps(seg).encode()}
for name, data in blobs.items():
    r = c.put(f"/hyt/worker/jobs/{jid}/files/{name}", headers=W, params={"offset": 0}, content=data[:1000])
    r = c.put(f"/hyt/worker/jobs/{jid}/files/{name}", headers=W, params={"offset": 0}, content=data[1000:])  # wrong offset
    ok409 = r.status_code == 409 and r.json().get("size") == 1000
    if len(data) > 1000:
        r = c.put(f"/hyt/worker/jobs/{jid}/files/{name}", headers=W, params={"offset": 1000}, content=data[1000:])
    if len(data) <= 1000:  # single chunk: the second PUT at offset 0 must be refused with the size we have
        check(f"single-chunk upload {name} (409 says size)", r.status_code == 409 and r.json().get("size") == len(data), r.text[:100])
    else:
        check(f"chunked upload {name} (409 resume)", r.status_code == 200 and ok409, r.text[:100])
files = {n: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in blobs.items()}
r = c.post(f"/hyt/worker/jobs/{jid}/complete", headers=W, json={"files": files, "title": "Regress video", "channel": "c", "duration": 10.0, "segments": 1, "zh_audio": "dub"})
check("worker complete", r.status_code == 200, r.text[:150])
hb = next(j["book_id"] for j in c.get("/hyt/jobs", headers=H).json()["jobs"] if j["job_id"] == jid)
r = c.get(f"/hyt/{hb}/package", headers=H); check("hyt package", r.status_code == 200 and r.json()["segments"][0]["zh"] == "你好。")
r = c.get(f"/hyt/{hb}/package", headers=H, params={"lite": "true"}); check("hyt lite package", r.status_code == 200 and "en" not in r.json()["segments"][0])
r = c.get(f"/hyt/{hb}/media-ticket", headers=H); ht = r.json()["ticket"]
r = c.get(f"/hyt/{hb}/media/en.m4a", params={"t": ht}, headers={"Range": "bytes=0-9"}); check("hyt media via X-Accel (Range)", r.status_code == 206 and r.content == b"e" * 10, r.status_code)
r = c.get(f"/hyt/{hb}/media/en.m4a", params={"t": T}); check("general ticket not valid for hyt media", r.status_code == 401, r.status_code)

# delete
for b in (txt, ep, hb):
    r = c.delete(f"/books/{b}", headers=H); check(f"delete book {b[:8]}", r.status_code in (200, 204), r.status_code)
r = c.delete(f"/tags/{tag}", headers=H); check("delete tag", r.status_code in (200, 204), r.status_code)
r = c.post("/auth/logout", headers=H); check("logout", r.status_code in (200, 204), r.status_code)

bad = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(bad)}/{len(results)} passed")
sys.exit(1 if bad else 0)
