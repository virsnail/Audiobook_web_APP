"""Parse YouTube json3 captions into timed words.

YouTube ASR captions (`en-orig`) carry one event per caption line, and inside it one
`seg` per word with `tOffsetMs` relative to the event start. Manual captions have one
seg per event and no offsets; for those the words are spread evenly over the event.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SPEAKER_MARK = ">>"


@dataclass(slots=True)
class Word:
    text: str
    start: float  # seconds
    end: float  # seconds
    speaker_change: bool = False  # a ">>" preceded this word


def _clean(text: str) -> str:
    return text.replace("\n", " ").strip()


def parse_json3(path: Path) -> list[Word]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw: list[tuple[str, float, float | None]] = []  # (text, start, event_end)
    for event in data.get("events", []):
        segs = event.get("segs")
        if not segs or "tStartMs" not in event:
            continue
        t0 = event["tStartMs"] / 1000.0
        dur = event.get("dDurationMs", 0) / 1000.0
        has_offsets = any("tOffsetMs" in s for s in segs[1:])
        if has_offsets or len(segs) > 1:
            for s in segs:
                text = _clean(s.get("utf8", ""))
                if text:
                    raw.append((text, t0 + s.get("tOffsetMs", 0) / 1000.0, t0 + dur))
        else:
            tokens = _clean(segs[0].get("utf8", "")).split()
            if not tokens:
                continue
            step = dur / len(tokens) if dur > 0 else 0.3
            for i, tok in enumerate(tokens):
                raw.append((tok, t0 + i * step, t0 + dur))

    words: list[Word] = []
    pending_speaker = False
    in_tag = False  # inside a sound tag such as "[music]" or "[clears throat]"
    for text, start, _ in raw:
        for tok in text.split():
            if tok == SPEAKER_MARK:
                pending_speaker = True
                continue
            if in_tag or tok.startswith("["):
                in_tag = "]" not in tok
                rest = tok.split("]", 1)[1] if "]" in tok else ""
                if not rest.strip():
                    continue
                tok = rest
            words.append(Word(tok, start, start, pending_speaker))
            pending_speaker = False

    words.sort(key=lambda w: w.start)
    # A word ends where the next one starts, capped so a long silence is not swallowed.
    for i, w in enumerate(words):
        nxt = words[i + 1].start if i + 1 < len(words) else w.start + 0.6
        w.end = max(w.start + 0.05, min(nxt, w.start + 1.2))
    return words
