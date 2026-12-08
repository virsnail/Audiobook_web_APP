"""Group timed words into sentences, then sentences into semantic chunks of 1-5 sentences.

Rules (no language model needed; YouTube ASR already punctuates):
- A sentence ends at a word ending in . ? ! (abbreviations and decimals excluded).
- A new chunk starts on a speaker change (">>"), after a long pause, when the chunk
  already holds MAX_SENTENCES sentences, or when adding the sentence would make it too long.
- Very short sentences ("Yeah.", "Right.") are glued to their neighbour so that a chunk is
  worth repeating.
- An over-long run-on sentence is split at its longest internal pause.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .captions import Word

MAX_SENTENCES = 5
TARGET_SECONDS = 14.0  # stop adding sentences once a chunk reaches this length ...
MAX_SECONDS = 26.0  # ... and never exceed this unless a single sentence is longer
LONG_SENTENCE_SECONDS = 20.0  # split run-on sentences longer than this
PAUSE_BREAK = 1.6  # seconds of silence that end a chunk
MIN_SENTENCE_WORDS = 4

_ABBREV = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "st.", "vs.", "etc.", "e.g.", "i.e.",
    "u.s.", "u.k.", "a.m.", "p.m.", "no.", "inc.", "ltd.", "co.", "mt.",
}
_END_RE = re.compile(r"[.?!]+[\"')\]]*$")


def _ends_sentence(token: str) -> bool:
    low = token.lower()
    if low in _ABBREV or re.fullmatch(r"(?:[a-z]\.){2,}", low):
        return False
    if re.fullmatch(r"\d+\.\d*", token):
        return False
    return bool(_END_RE.search(token))


@dataclass(slots=True)
class Sentence:
    words: list[Word]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def speaker_change(self) -> bool:
        return self.words[0].speaker_change


@dataclass(slots=True)
class Chunk:
    sentences: list[Sentence] = field(default_factory=list)

    @property
    def words(self) -> list[Word]:
        return [w for s in self.sentences for w in s.words]

    @property
    def start(self) -> float:
        return self.sentences[0].start

    @property
    def end(self) -> float:
        return self.sentences[-1].end

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.sentences)


def split_sentences(words: list[Word]) -> list[Sentence]:
    sentences: list[Sentence] = []
    current: list[Word] = []
    for i, w in enumerate(words):
        if current and w.speaker_change:
            sentences.append(Sentence(current))
            current = []
        current.append(w)
        nxt_gap = words[i + 1].start - w.start if i + 1 < len(words) else 0.0
        if _ends_sentence(w.text) or nxt_gap > 3.0:
            sentences.append(Sentence(current))
            current = []
    if current:
        sentences.append(Sentence(current))
    out: list[Sentence] = []
    for s in sentences:
        out.extend(_split_long(s))
    return out


def _split_long(s: Sentence) -> list[Sentence]:
    """Split a run-on sentence at the biggest pause (prefer one after a comma)."""
    if s.duration <= LONG_SENTENCE_SECONDS or len(s.words) < 8:
        return [s]
    ws = s.words
    best_i, best_score = None, -1.0
    lo, hi = len(ws) // 4, len(ws) * 3 // 4
    for i in range(max(lo, 1), max(hi, 2)):
        gap = ws[i].start - ws[i - 1].start
        score = gap + (0.8 if ws[i - 1].text.endswith((",", ";", ":")) else 0.0)
        if score > best_score:
            best_i, best_score = i, score
    if best_i is None:
        return [s]
    return _split_long(Sentence(ws[:best_i])) + _split_long(Sentence(ws[best_i:]))


def group_chunks(sentences: list[Sentence]) -> list[Chunk]:
    # Glue very short sentences to the previous one of the same speaker.
    merged: list[Sentence] = []
    for s in sentences:
        if (
            merged
            and len(s.words) < MIN_SENTENCE_WORDS
            and not s.speaker_change
            and s.start - merged[-1].end < PAUSE_BREAK
        ):
            merged[-1] = Sentence(merged[-1].words + s.words)
        else:
            merged.append(s)

    chunks: list[Chunk] = []
    cur = Chunk()
    for s in merged:
        if cur.sentences:
            dur_if_added = s.end - cur.start
            gap = s.start - cur.end
            if (
                s.speaker_change
                or gap > PAUSE_BREAK
                or len(cur.sentences) >= MAX_SENTENCES
                or (cur.end - cur.start) >= TARGET_SECONDS
                or dur_if_added > MAX_SECONDS
            ):
                chunks.append(cur)
                cur = Chunk()
        cur.sentences.append(s)
    if cur.sentences:
        chunks.append(cur)

    # A lone tiny chunk (e.g. "Yeah." from the other speaker) is merged backwards so
    # that every chunk carries meaning; speaker turns inside a chunk are kept in the text.
    out: list[Chunk] = []
    for c in chunks:
        if out and len(c.words) < MIN_SENTENCE_WORDS and c.start - out[-1].end < PAUSE_BREAK:
            out[-1].sentences.extend(c.sentences)
        else:
            out.append(c)
    return out


def chunk_bounds(chunks: list[Chunk], duration: float) -> list[tuple[float, float]]:
    """Playback range per chunk, padded a little but never overlapping a neighbour."""
    bounds: list[tuple[float, float]] = []
    for i, c in enumerate(chunks):
        prev_end = bounds[-1][1] if bounds else 0.0
        nxt_start = chunks[i + 1].start if i + 1 < len(chunks) else duration
        start = max(prev_end, c.start - 0.15)
        end = min(nxt_start, c.end + 0.35, duration if duration > 0 else c.end + 0.35)
        bounds.append((round(start, 3), round(max(end, start + 0.3), 3)))
    return bounds


def chunk_text(chunk: Chunk) -> str:
    """Display text: speaker turns inside a chunk are shown as a new line with an em dash."""
    parts: list[str] = []
    for s in chunk.sentences:
        if parts and s.speaker_change:
            parts.append("\n— " + s.text)
        else:
            parts.append(s.text)
    return " ".join(parts).replace(" \n", "\n").strip()
