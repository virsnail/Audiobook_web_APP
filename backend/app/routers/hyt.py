"""HearYoutube API.

User side (JWT):        submit a YouTube URL, list jobs, read storage use, read a package,
                        stream media (auth check here, bytes served by nginx X-Accel-Redirect).
Worker side (X-Worker-Token): the home worker claims jobs, reports progress, uploads files
                        in chunks and completes or fails the job.
Contract with the worker: docs/contracts.md (K-01 jobs API, K-02 package format).
Red lines: backend/CLAUDE.md (RL1 media never altered, RL4 old AR features intact).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.book import Book
from app.models.hyt import HytJob
from app.models.tag import BookTag, Tag
from app.models.user import User
from app.routers.books import _ensure_book_access
from app.utils import media_ticket as media_ticket_lib
from app.utils.alerts import alert_later
from app.utils.deps import get_current_user

router = APIRouter()
worker_router = APIRouter()

HYT_DIR = "hyt"  # under MEDIA_PATH/books, so the existing delete-book code removes it
TAG_NAME = "HearYoutube"
MAX_ATTEMPTS = 3
RATE_LIMIT_GIVE_UP = timedelta(days=3)
STALE_AFTER = timedelta(minutes=30)  # a processing job without heartbeat is re-queued
MAX_CHUNK = 16 * 1024 * 1024
# Files the worker may upload / users may stream. Anything else is refused (path safety).
UPLOAD_NAMES = {"video.mp4", "en.m4a", "zh.m4a", "zh_tts.mp3", "thumb.jpg", "en.json3", "zh.json3", "segments.json"}
MEDIA_TYPES = {"video.mp4": "video/mp4", "en.m4a": "audio/mp4", "zh.m4a": "audio/mp4",
               "zh_tts.mp3": "audio/mpeg", "thumb.jpg": "image/jpeg"}
_VIDEO_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)


def parse_video_id(url: str) -> Optional[str]:
    m = _VIDEO_ID_RE.search(url.strip())
    return m.group(1) if m else None


def _books_root() -> str:
    return os.path.join(settings.MEDIA_PATH, "books")


def _video_dir(video_id: str) -> str:
    return os.path.join(_books_root(), HYT_DIR, video_id)


def _dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _storage() -> dict:
    root = os.path.join(_books_root(), HYT_DIR)
    os.makedirs(root, exist_ok=True)
    du = shutil.disk_usage(root)
    return {
        "used_bytes": _dir_size(root),
        "cap_bytes": int(settings.HYT_STORAGE_CAP_GB * 1024**3),
        "disk_free_bytes": du.free,
        "min_disk_free_bytes": int(settings.HYT_MIN_DISK_FREE_GB * 1024**3),
    }


async def _hyt_tag(db: AsyncSession, fallback_owner: User) -> Tag:
    """One shared "HearYoutube" tag, owned by the admin so every user sees a single chip."""
    owner = None
    if settings.ADMIN_EMAIL:
        owner = (await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))).scalar_one_or_none()
    if owner is None:
        owner = (await db.execute(select(User).where(User.is_admin == True).limit(1))).scalar_one_or_none()  # noqa: E712
    owner = owner or fallback_owner
    tag = (await db.execute(select(Tag).where(Tag.name == TAG_NAME, Tag.owner_id == owner.id))).scalar_one_or_none()
    if tag is None:
        tag = Tag(name=TAG_NAME, owner_id=owner.id)
        db.add(tag)
        await db.flush()
    return tag


def _job_json(job: HytJob, book: Optional[Book]) -> dict:
    return {
        "job_id": str(job.id),
        "book_id": str(job.book_id),
        "video_id": job.video_id,
        "url": job.url,
        "title": book.title if book else job.video_id,
        "status": job.status,
        "stage": job.stage,
        "message": job.message,
        "error": job.error,
        "attempts": job.attempts,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }


# ============================ user API ============================

class SubmitBody(BaseModel):
    url: str = Field(..., min_length=10, max_length=500)


@router.post("/jobs", summary="Submit a YouTube URL｜提交 YouTube 链接")
async def submit_job(body: SubmitBody, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video_id = parse_video_id(body.url)
    if not video_id:
        raise HTTPException(400, "Not a YouTube video URL｜不是有效的 YouTube 视频链接")

    job = (await db.execute(select(HytJob).where(HytJob.video_id == video_id))).scalar_one_or_none()
    if job:
        book = await db.get(Book, job.book_id)
        if job.status == "failed":  # resubmitting a failed video retries it
            job.status, job.attempts, job.error, job.not_before = "queued", 0, None, None
            job.stage, job.message = "queued", "Re-queued｜已重新排队"
            if book:
                book.processing_status, book.processing_error = "processing", None
            await db.commit()
        return _job_json(job, book)

    st = _storage()
    if st["used_bytes"] >= st["cap_bytes"]:
        raise HTTPException(507, "HearYoutube storage is full (15 GB). Delete an old video first.｜存储已满，请先删除旧视频")
    if st["disk_free_bytes"] < st["min_disk_free_bytes"]:
        raise HTTPException(507, "Server disk is low. Ask the admin.｜服务器磁盘空间不足，请联系管理员")

    book = Book(
        owner_id=user.id,
        title=f"YouTube {video_id}",
        author="",
        storage_path=f"{HYT_DIR}/{video_id}",
        is_public=True,  # every logged-in AR user may listen (decided 2026-12-08)
        book_type="hyt",
        processing_status="processing",
    )
    db.add(book)
    await db.flush()
    job = HytJob(book_id=book.id, created_by=user.id, url=f"https://www.youtube.com/watch?v={video_id}",
                 video_id=video_id, status="queued", stage="queued",
                 message="Waiting for the home worker｜等待家中工作机处理")
    db.add(job)
    tag = await _hyt_tag(db, user)
    db.add(BookTag(book_id=book.id, tag_id=tag.id))
    await db.commit()
    return _job_json(job, book)


@router.get("/jobs", summary="Recent HearYoutube jobs｜最近的任务")
async def list_jobs(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(HytJob, Book).join(Book, Book.id == HytJob.book_id)
        .where(or_(Book.is_public == True, Book.owner_id == user.id))  # noqa: E712
        .order_by(HytJob.created_at.desc()).limit(50)
    )).all()
    return {"jobs": [_job_json(j, b) for j, b in rows], "storage": _storage()}


@router.post("/jobs/{job_id}/retry", summary="Retry a failed job｜重试")
async def retry_job(job_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    job = await db.get(HytJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    book = await db.get(Book, job.book_id)
    if not user.is_admin and (not book or book.owner_id != user.id):
        raise HTTPException(403, "Only the submitter or an admin can retry")
    job.status, job.attempts, job.error, job.not_before = "queued", 0, None, None
    job.stage, job.message = "queued", "Re-queued｜已重新排队"
    if book:
        book.processing_status, book.processing_error = "processing", None
    await db.commit()
    return _job_json(job, book)


async def _ready_hyt_book(db: AsyncSession, book_id: uuid.UUID, user: User) -> Book:
    book = await _ensure_book_access(db, book_id, user)
    if book.book_type != "hyt":
        raise HTTPException(404, "Not a HearYoutube item")
    return book


@router.get("/{book_id}/package", summary="Segments and metadata｜分段与元数据")
async def get_package(
    book_id: uuid.UUID,
    lite: bool = Query(False, description="timing only: no text, no keywords (Listening mode)"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    book = await _ready_hyt_book(db, book_id, user)
    path = os.path.join(_books_root(), book.storage_path, "segments.json")
    if book.processing_status != "ready" or not os.path.exists(path):
        raise HTTPException(409, "Still processing｜仍在处理中")
    with open(path, encoding="utf-8") as f:
        pkg = json.load(f)
    if lite:
        keep = ("i", "start", "end", "tts")
        pkg["segments"] = [{k: s[k] for k in keep if k in s} for s in pkg["segments"]]
    pkg["book_id"] = str(book.id)
    return JSONResponse(pkg, headers={"Cache-Control": "private, max-age=300"})


# Media tickets: <audio>/<video> cannot send an Authorization header, so media URLs carry a
# short-lived ticket scoped to one book and one user instead of the 7-day login JWT.
def make_ticket(book_id: uuid.UUID, user_id: uuid.UUID, now: Optional[datetime] = None) -> tuple[str, int]:
    return media_ticket_lib.make_ticket(f"hyt-media|{book_id}", user_id, now)


def check_ticket(ticket: str, book_id: uuid.UUID, now: Optional[datetime] = None) -> uuid.UUID:
    """Return the user id inside a valid ticket for this book, else raise 401."""
    user_id = media_ticket_lib.read_ticket(ticket, f"hyt-media|{book_id}", now)
    if user_id is None:
        raise HTTPException(401, "Media link expired or invalid, reload the page｜链接已过期或无效，请刷新页面")
    return user_id


@router.get("/{book_id}/media-ticket", summary="Short-lived media ticket｜媒体临时票据")
async def media_ticket(book_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _ready_hyt_book(db, book_id, user)
    ticket, exp = make_ticket(book_id, user.id)
    return {"ticket": ticket, "expires": exp}


@router.get("/{book_id}/media/{name}", summary="Stream media (nginx serves the bytes)｜媒体流")
async def get_media(
    book_id: uuid.UUID,
    name: str,
    t: str = Query(..., description="media ticket from /media-ticket"),
    db: AsyncSession = Depends(get_db),
):
    if name not in MEDIA_TYPES:
        raise HTTPException(404, "Unknown media")
    user = await db.get(User, check_ticket(t, book_id))
    if not user or not user.is_active:
        raise HTTPException(401, "User not found")
    book = await _ready_hyt_book(db, book_id, user)
    path = os.path.join(_books_root(), book.storage_path, name)
    if not os.path.exists(path):
        raise HTTPException(404, "Media not found")
    # nginx `location /_hyt_media/ { internal; }` streams the file with Range support.
    return Response(
        status_code=200,
        headers={
            "X-Accel-Redirect": f"/_hyt_media/{book.storage_path}/{name}",
            "Content-Type": MEDIA_TYPES[name],
            "Cache-Control": "private, max-age=604800",
        },
    )


# ============================ worker API ============================

async def require_worker(x_worker_token: str = Header(default="")) -> None:
    expected = settings.HYT_WORKER_TOKEN
    if not expected or not hmac.compare_digest(x_worker_token.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid worker token")


async def _job_or_404(db: AsyncSession, job_id: uuid.UUID) -> HytJob:
    job = await db.get(HytJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found (deleted?)")
    return job


@worker_router.post("/claim", dependencies=[Depends(require_worker)])
async def claim(db: AsyncSession = Depends(get_db)):
    now = datetime.utcnow()
    job = (await db.execute(
        select(HytJob).where(or_(
            and_(HytJob.status == "queued", or_(HytJob.not_before.is_(None), HytJob.not_before <= now)),
            and_(HytJob.status == "processing", HytJob.heartbeat_at < now - STALE_AFTER),
        )).order_by(HytJob.created_at).limit(1).with_for_update(skip_locked=True)
    )).scalar_one_or_none()
    if not job:
        return Response(status_code=204)
    if job.attempts >= MAX_ATTEMPTS:
        await _mark_failed(db, job, job.error or "Too many attempts｜重试次数过多")
        await db.commit()
        return Response(status_code=204)
    job.status, job.attempts, job.heartbeat_at = "processing", job.attempts + 1, now
    job.stage, job.message = "claimed", "Home worker started｜家中工作机已开始处理"
    await db.commit()
    return {"job_id": str(job.id), "url": job.url, "video_id": job.video_id,
            "max_height": settings.HYT_MAX_HEIGHT, "attempt": job.attempts}


class ProgressBody(BaseModel):
    stage: str = Field(..., max_length=30)
    message: str = Field("", max_length=500)


@worker_router.post("/jobs/{job_id}/progress", dependencies=[Depends(require_worker)])
async def progress(job_id: uuid.UUID, body: ProgressBody, db: AsyncSession = Depends(get_db)):
    job = await _job_or_404(db, job_id)
    job.stage, job.message, job.heartbeat_at = body.stage, body.message, datetime.utcnow()
    await db.commit()
    return {"ok": True}


def _upload_dir(job: HytJob) -> str:
    return os.path.join(_video_dir(job.video_id), ".upload")


@worker_router.put("/jobs/{job_id}/files/{name}", dependencies=[Depends(require_worker)])
async def upload_chunk(job_id: uuid.UUID, name: str, request: Request,
                       offset: int = Query(..., ge=0), db: AsyncSession = Depends(get_db)):
    if name not in UPLOAD_NAMES:
        raise HTTPException(400, "File name not allowed")
    job = await _job_or_404(db, job_id)
    if job.status != "processing":
        raise HTTPException(409, f"Job is {job.status}")
    st = shutil.disk_usage(_books_root())
    if st.free < settings.HYT_MIN_DISK_FREE_GB * 1024**3:
        raise HTTPException(507, "VPS disk below the free-space floor")
    os.makedirs(_upload_dir(job), exist_ok=True)
    part = os.path.join(_upload_dir(job), name + ".part")
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if offset != have:
        return JSONResponse({"size": have}, status_code=409)
    data = await request.body()
    if len(data) > MAX_CHUNK:
        raise HTTPException(413, "Chunk too large")
    with open(part, "ab") as f:
        f.write(data)
    job.heartbeat_at = datetime.utcnow()
    await db.commit()
    return {"size": have + len(data)}


class FileMeta(BaseModel):
    size: int
    sha256: str


class CompleteBody(BaseModel):
    files: dict[str, FileMeta]
    title: str = Field(..., max_length=500)
    channel: str = Field("", max_length=255)
    duration: float
    segments: int
    zh_audio: str


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _validate_package(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        pkg = json.load(f)
    segs = pkg.get("segments")
    if pkg.get("schema") != 1 or not isinstance(segs, list) or not segs:
        raise HTTPException(400, "segments.json: bad schema")
    prev_end = 0.0
    for s in segs:
        if not (isinstance(s.get("start"), (int, float)) and isinstance(s.get("end"), (int, float))):
            raise HTTPException(400, "segments.json: bad times")
        if s["end"] <= s["start"] or s["start"] < prev_end - 0.001:
            raise HTTPException(400, f"segments.json: overlapping or empty segment {s.get('i')}")
        prev_end = s["end"]
    return pkg


@worker_router.post("/jobs/{job_id}/complete", dependencies=[Depends(require_worker)])
async def complete(job_id: uuid.UUID, body: CompleteBody, db: AsyncSession = Depends(get_db)):
    job = await _job_or_404(db, job_id)
    if "segments.json" not in body.files or "video.mp4" not in body.files or "en.m4a" not in body.files:
        raise HTTPException(400, "segments.json, video.mp4 and en.m4a are required")
    up = _upload_dir(job)
    for name, meta in body.files.items():
        if name not in UPLOAD_NAMES:
            raise HTTPException(400, f"File name not allowed: {name}")
        part = os.path.join(up, name + ".part")
        if not os.path.exists(part) or os.path.getsize(part) != meta.size:
            raise HTTPException(409, f"{name}: size mismatch, re-upload")
        if _sha256(part) != meta.sha256:
            os.remove(part)
            raise HTTPException(409, f"{name}: checksum mismatch, re-upload")
    pkg = _validate_package(os.path.join(up, "segments.json.part"))
    final = _video_dir(job.video_id)
    for name in body.files:  # segments.json last: it marks the package as complete
        if name != "segments.json":
            os.replace(os.path.join(up, name + ".part"), os.path.join(final, name))
    os.replace(os.path.join(up, "segments.json.part"), os.path.join(final, "segments.json"))
    shutil.rmtree(up, ignore_errors=True)

    book = await db.get(Book, job.book_id)
    if book:
        book.title = body.title[:500]
        book.author = body.channel[:255]
        book.description = f"HearYoutube · {job.url} · zh audio: {'YouTube dub' if body.zh_audio == 'dub' else 'TTS'}"
        book.total_duration = int(body.duration)
        book.total_segments = len(pkg["segments"])
        book.cover_path = f"{book.storage_path}/thumb.jpg" if "thumb.jpg" in body.files else None
        book.processing_status, book.processing_error = "ready", None
    job.status, job.stage, job.error = "done", "done", None
    job.message = f"Ready: {len(pkg['segments'])} segments｜完成：{len(pkg['segments'])} 段"
    await db.commit()
    return {"ok": True}


class FailBody(BaseModel):
    error: str = Field(..., max_length=2000)
    retryable: bool = True
    # A third-party service said "too many requests": wait retry_after seconds and do not count the
    # attempt, so a busy day cannot use up MAX_ATTEMPTS. Jobs older than RATE_LIMIT_GIVE_UP fail.
    rate_limited: bool = False
    retry_after: Optional[int] = Field(None, ge=60, le=86400)


async def _mark_failed(db: AsyncSession, job: HytJob, error: str) -> None:
    job.status, job.stage, job.error = "failed", "failed", error
    job.message = "Failed｜失败"
    book = await db.get(Book, job.book_id)
    if book:
        book.processing_status, book.processing_error = "failed", error[:2000]
    # Q20: the final failure (not a retry) is e-mailed with its reason.
    title = book.title if book else job.video_id
    alert_later(f"HearYoutube job failed: {title}", (
        f"Reason｜原因:\n{error}\n\n"
        f"Video｜视频: {job.url}\n"
        f"Attempts｜尝试次数: {job.attempts}/{MAX_ATTEMPTS}\n"
        f"Submitted｜提交时间: {job.created_at or datetime.utcnow():%Y-%m-%d %H:%M} UTC\n"
        f"Job id: {job.id}\n\n"
        "To try again, submit the same URL on the HearYoutube page.｜重新提交同一个链接即可再试。"))


class AlertBody(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    detail: str = Field("", max_length=4000)


@worker_router.post("/alert", dependencies=[Depends(require_worker)])
async def worker_alert(body: AlertBody):
    """The home worker reports a problem that is not a job failure (e.g. a package self-test)."""
    alert_later(body.subject, body.detail)
    return {"ok": True}


@worker_router.post("/jobs/{job_id}/fail", dependencies=[Depends(require_worker)])
async def fail(job_id: uuid.UUID, body: FailBody, db: AsyncSession = Depends(get_db)):
    job = await _job_or_404(db, job_id)
    now = datetime.utcnow()
    if body.rate_limited and job.created_at and now - job.created_at < RATE_LIMIT_GIVE_UP:
        job.attempts = max(0, job.attempts - 1)
        wake = now + timedelta(seconds=body.retry_after or 3 * 3600)
        job.status, job.stage, job.error, job.not_before = "queued", "waiting", body.error, wake
        job.message = (f"Translation service busy, trying again after {wake:%H:%M} UTC"
                       f"｜翻译服务限流，UTC {wake:%H:%M} 后自动再试")
    elif body.retryable and job.attempts < MAX_ATTEMPTS:
        job.status, job.stage, job.error = "queued", "retry", body.error
        job.not_before = datetime.utcnow() + timedelta(minutes=10 * job.attempts)
        job.message = f"Retry {job.attempts}/{MAX_ATTEMPTS - 1} later｜稍后重试"
    else:
        await _mark_failed(db, job, body.error)
    await db.commit()
    return {"ok": True}
