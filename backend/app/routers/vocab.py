"""Personal vocabulary API (K-06): the words a user marked as known in HearYoutube.

GET    /vocab            list (newest first) + counts
PUT    /vocab/{lemma}    add or update one word (idempotent)
DELETE /vocab/{lemma}    remove it (the player shows it as a key word again)
Every row belongs to the logged-in user; nobody sees anyone else's list.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.book import Book
from app.models.user import User
from app.models.vocab import VOCAB_STATUSES, VocabEntry
from app.routers.books import _ensure_book_access
from app.utils.deps import get_current_user

router = APIRouter()

# A word or a short phrase ("figure out", "well-being", "don't"): letters, spaces, - and '.
_LEMMA_RE = re.compile(r"^[a-z][a-z' -]{0,78}[a-z]$|^[a-z]$")


def normalize_lemma(raw: str) -> str:
    lemma = re.sub(r"\s+", " ", raw.strip().lower().replace("’", "'"))
    if not _LEMMA_RE.match(lemma):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid word｜单词格式不对")
    return lemma


class VocabIn(BaseModel):
    pos: Optional[str] = Field(None, max_length=10)
    zh: Optional[str] = Field(None, max_length=120)
    cefr: Optional[str] = Field(None, max_length=4)
    status: str = Field("known", max_length=20)
    book_id: Optional[uuid.UUID] = None
    example: Optional[str] = Field(None, max_length=600)


class VocabOut(BaseModel):
    lemma: str
    pos: Optional[str]
    zh: Optional[str]
    cefr: Optional[str]
    status: str
    book_id: Optional[str]
    book_title: Optional[str]
    example: Optional[str]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


def _out(e: VocabEntry, title: Optional[str]) -> VocabOut:
    return VocabOut(lemma=e.lemma, pos=e.pos, zh=e.zh, cefr=e.cefr, status=e.status,
                    book_id=str(e.book_id) if e.book_id else None, book_title=title,
                    example=e.example, created_at=e.created_at, updated_at=e.updated_at)


@router.get("", summary="My vocabulary｜我的词汇表")
async def list_vocab(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(VocabEntry, Book.title)
        .outerjoin(Book, Book.id == VocabEntry.book_id)
        .where(VocabEntry.user_id == user.id)
        .order_by(VocabEntry.updated_at.desc())
    )).all()
    items = [_out(e, t) for e, t in rows]
    counts = {s: sum(1 for i in items if i.status == s) for s in VOCAB_STATUSES}
    return {"items": items, "counts": counts}


@router.put("/{lemma}", summary="Add or update a word｜加入或更新单词")
async def put_vocab(lemma: str, body: VocabIn, user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)) -> VocabOut:
    lemma = normalize_lemma(lemma)
    if body.status not in VOCAB_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {VOCAB_STATUSES}")
    title = None
    if body.book_id is not None:
        # Only link a book this user may open (same rule as the player); otherwise drop the link,
        # so the list can never reveal the title of somebody else's private book.
        try:
            title = (await _ensure_book_access(db, body.book_id, user)).title
        except HTTPException:
            title = None
    e = (await db.execute(select(VocabEntry).where(VocabEntry.user_id == user.id,
                                                   VocabEntry.lemma == lemma))).scalar_one_or_none()
    if e is None:
        e = VocabEntry(user_id=user.id, lemma=lemma)
        db.add(e)
    e.pos, e.zh, e.cefr, e.status = body.pos, body.zh, body.cefr, body.status
    e.book_id = body.book_id if title is not None else None
    e.example = body.example
    e.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(e)
    return _out(e, title)


@router.delete("/{lemma}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove a word｜移出词汇表")
async def delete_vocab(lemma: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    lemma = normalize_lemma(lemma)
    await db.execute(delete(VocabEntry).where(VocabEntry.user_id == user.id, VocabEntry.lemma == lemma))
    await db.commit()
