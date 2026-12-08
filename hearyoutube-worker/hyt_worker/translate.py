"""Pluggable English -> Simplified Chinese translation.

Every backend implements `Translator.translate_batch(texts) -> list[str]` with exactly one
output per input. To add a free LLM API later, write one class and register it in
`make_translator`; the pipeline does not change.
"""

from __future__ import annotations

import logging
import time
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

MAX_BATCH_CHARS = 3500  # Google's free endpoint rejects very long requests
SEP = "\n"


class Translator(Protocol):
    name: str

    def translate_batch(self, texts: list[str]) -> list[str]: ...


def _batches(texts: list[str], limit: int = MAX_BATCH_CHARS) -> list[list[int]]:
    out: list[list[int]] = []
    cur: list[int] = []
    size = 0
    for i, t in enumerate(texts):
        n = len(t) + 1
        if cur and size + n > limit:
            out.append(cur)
            cur, size = [], 0
        cur.append(i)
        size += n
    if cur:
        out.append(cur)
    return out


class GoogleGtxTranslator:
    """Google Translate's free web endpoint (the same one `translators` uses), called directly."""

    name = "google-gtx"
    URL = "https://translate.googleapis.com/translate_a/single"

    def __init__(self, target: str = "zh-CN", pause: float = 1.0) -> None:
        self.target = target
        self.pause = pause  # polite delay between requests
        self.client = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"})

    def _one(self, text: str) -> str:
        for attempt in range(4):
            try:
                r = self.client.post(
                    self.URL,
                    params={"client": "gtx", "sl": "en", "tl": self.target, "dt": "t"},
                    data={"q": text},
                )
                r.raise_for_status()
                return "".join(part[0] for part in r.json()[0] if part and part[0])
            except (httpx.HTTPError, ValueError, IndexError, TypeError) as e:
                wait = 2 ** (attempt + 1)
                log.warning("google-gtx failed (%s), retry in %ss", e, wait)
                time.sleep(wait)
        raise RuntimeError("google-gtx: giving up after 4 attempts")

    def translate_batch(self, texts: list[str]) -> list[str]:
        result: list[str] = [""] * len(texts)
        for idx in _batches([t.replace(SEP, " ") for t in texts]):
            joined = SEP.join(texts[i].replace(SEP, " ") for i in idx)
            lines = self._one(joined).split(SEP)
            if len(lines) != len(idx):  # the service merged lines: fall back to one by one
                log.info("batch of %d came back as %d lines, translating singly", len(idx), len(lines))
                lines = []
                for i in idx:
                    lines.append(self._one(texts[i]))
                    time.sleep(self.pause / 2)
            for i, line in zip(idx, lines):
                result[i] = line.strip()
            time.sleep(self.pause)
        return result


class TranslatorsLibTranslator:
    """Fallback through the `translators` package (Google engine)."""

    name = "translators-google"

    def __init__(self, engine: str = "google") -> None:
        self.engine = engine

    def translate_batch(self, texts: list[str]) -> list[str]:
        import translators as ts  # imported lazily: it probes the network on import

        out = []
        for t in texts:
            out.append(ts.translate_text(t, translator=self.engine, from_language="en", to_language="zh-CN"))
            time.sleep(0.5)
        return out


class FallbackTranslator:
    """Try each translator in order; the first that succeeds for the whole batch wins."""

    def __init__(self, chain: list[Translator]) -> None:
        self.chain = chain
        self.name = "+".join(t.name for t in chain)

    def translate_batch(self, texts: list[str]) -> list[str]:
        if not texts:
            return []
        last: Exception | None = None
        for t in self.chain:
            try:
                out = t.translate_batch(texts)
                if len(out) == len(texts):
                    return out
            except Exception as e:  # noqa: BLE001 - any backend failure means "try the next one"
                log.warning("translator %s failed: %s", t.name, e)
                last = e
        raise RuntimeError(f"all translators failed: {last}")


def make_translator(spec: str = "google-gtx,translators") -> Translator:
    registry = {"google-gtx": GoogleGtxTranslator, "translators": TranslatorsLibTranslator}
    chain = [registry[name.strip()]() for name in spec.split(",") if name.strip()]
    return FallbackTranslator(chain)
