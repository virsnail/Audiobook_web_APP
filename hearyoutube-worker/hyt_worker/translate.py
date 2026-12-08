"""Pluggable English -> Simplified Chinese translation.

Every backend implements `Translator.translate_batch(texts) -> list[str]` with exactly one
output per input. To add a free LLM API later, write one class and register it in
`make_translator`; the pipeline does not change.
"""

from __future__ import annotations

import logging
import json
from pathlib import Path
import time
from urllib.parse import urlencode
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


def _blanks(texts: list[str], out: list[str]) -> list[int]:
    """Positions where real source text came back as an empty translation.

    Google sometimes answers a whole batch with "" (HTTP 200, right length) instead of a 429: a
    quiet soft limit, seen on 2026-12-09 for 19 consecutive chunks. Such an answer is a failure.
    """
    return [i for i, (t, z) in enumerate(zip(texts, out)) if t.strip() and not (z or "").strip()]


class EmptyAnswer(ValueError):
    """The service answered, but with empty translations for real text."""


class RateLimited(RuntimeError):
    """The service said "too many requests" (HTTP 429). Stop asking; the job waits hours, not seconds."""


class GoogleDictTranslator:
    """Keyless Google Translate, `translate_a/t?client=dict-chrome-ex` (the Chrome dictionary client).

    The primary free path since Google began answering 429 to the `gtx` client id itself
    (reported from many networks from 2026-09-14; measured on the NAS 2026-12-08: dict-chrome-ex 200,
    gtx 429 at the same minute). It batches natively: many `q` fields in, a JSON array of the same
    length out, so chunks never have to be glued together and split again.
    """

    name = "google-dict"
    provider = "google"
    URL = "https://translate.googleapis.com/translate_a/t"

    def __init__(self, target: str = "zh-CN", pause: float = 3.0) -> None:
        self.target = target
        self.pause = pause  # polite delay between requests
        self.client = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"})

    def _post(self, texts: list[str]) -> list[str]:
        body = urlencode([("q", t) for t in texts])
        for attempt in range(3):
            try:
                r = self.client.post(self.URL, params={"client": "dict-chrome-ex", "sl": "en", "tl": self.target},
                                     content=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
                if r.status_code == 429:
                    raise RateLimited("google-dict: HTTP 429 Too Many Requests")
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, list):
                    raise ValueError(f"expected a JSON array, got {str(data)[:80]}")
                # ["译文", …] when the source language is given; [["译文", "en"], …] with sl=auto.
                out = [x[0] if isinstance(x, list) else x for x in data]
                if len(out) != len(texts) or not all(isinstance(x, str) for x in out):
                    raise ValueError(f"expected {len(texts)} strings, got {str(data)[:80]}")
                if blank := _blanks(texts, out):
                    raise EmptyAnswer(f"{len(blank)} of {len(texts)} lines came back empty")
                return out
            except RateLimited:
                raise
            except (httpx.HTTPError, ValueError, IndexError, TypeError) as e:
                if attempt == 2:
                    raise RuntimeError(f"google-dict: {e}") from e
                # An empty answer is a soft limit: give Google longer to cool down.
                wait = 20 * (attempt + 1) if isinstance(e, EmptyAnswer) else 2 ** (attempt + 2)
                log.warning("google-dict failed (%s), retry in %ss", e, wait)
                time.sleep(wait)
        raise AssertionError("unreachable")

    def translate_batch(self, texts: list[str]) -> list[str]:
        result: list[str] = [""] * len(texts)
        for idx in _batches(texts):
            for i, zh in zip(idx, self._post([texts[i] for i in idx])):
                result[i] = zh.strip()
            time.sleep(self.pause)
        return result


class GoogleGtxTranslator:
    """Google Translate's free web endpoint (the same one `translators` uses), called directly."""

    name = "google-gtx"
    provider = "google"
    URL = "https://translate.googleapis.com/translate_a/single"

    def __init__(self, target: str = "zh-CN", pause: float = 3.0) -> None:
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
                if r.status_code == 429:
                    # Respect the limit: no quick retries, the whole job backs off for hours.
                    raise RateLimited("google-gtx: HTTP 429 Too Many Requests")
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
    """Fallback through the `translators` package; `engine` picks the service (google, bing, alibaba…).

    Bing and Alibaba do not share Google's rate limit, so they keep a job going when the home IP
    gets HTTP 429 from Google.
    """

    TARGET = {"google": "zh-CN", "bing": "zh-Hans"}

    def __init__(self, engine: str = "google") -> None:
        self.engine = engine
        self.name = f"translators-{engine}"
        self.provider = engine

    def translate_batch(self, texts: list[str]) -> list[str]:
        try:
            import translators as ts  # imported lazily: it probes the network on import
        except ImportError as e:
            raise RuntimeError("translators is not installed (removed on purpose: it pulls in js2py, which has an "
                               "unfixed sandbox-escape advisory); pip install translators only if you accept that") from e

        out = []
        for t in texts:
            zh = ts.translate_text(t, translator=self.engine, from_language="en",
                                   to_language=self.TARGET.get(self.engine, "zh"))
            if not isinstance(zh, str) or not zh.strip():
                raise RuntimeError(f"{self.name}: empty answer")
            out.append(zh)
            time.sleep(0.5)
        return out


class FallbackTranslator:
    """Try each translator in order; the first that succeeds for the whole batch wins.

    A 429 is respected, not routed around: once a provider says "too many requests", the chain skips
    every other backend of the same provider and the job backs off (RateLimited). Other failures
    (endpoint changed, server error, bad answer) move on to the next backend.
    """

    def __init__(self, chain: list[Translator]) -> None:
        self.chain = chain
        self.name = "+".join(t.name for t in chain)

    def translate_batch(self, texts: list[str]) -> list[str]:
        if not texts:
            return []
        last: Exception | None = None
        limited = False
        limited_providers: set[str] = set()
        for t in self.chain:
            provider = getattr(t, "provider", t.name)
            if provider in limited_providers:
                log.info("skipping %s: %s already said 429", t.name, provider)
                continue
            try:
                out = t.translate_batch(texts)
                if len(out) != len(texts):
                    raise ValueError(f"{len(out)} answers for {len(texts)} lines")
                if blank := _blanks(texts, out):
                    raise EmptyAnswer(f"{len(blank)} of {len(texts)} lines came back empty")
                return out
            except Exception as e:  # noqa: BLE001 - any backend failure means "try the next one"
                log.warning("translator %s failed: %s", t.name, e)
                last = e
                if isinstance(e, RateLimited):
                    limited = True
                    limited_providers.add(provider)
        if limited:
            raise RateLimited(f"all translators failed, rate limited: {last}")
        raise RuntimeError(f"all translators failed: {last}")


class CachedTranslator:
    """Remembers every finished translation in a JSON file and saves after each small batch.

    A job that fails half way (rate limit, network) keeps what it has; the retry translates only
    what is missing. The file lives in the job's work folder, which is kept until the job succeeds.
    """

    STEP = 40

    def __init__(self, inner: Translator, path: Path) -> None:
        self.inner, self.path = inner, path
        self.name = inner.name
        try:
            self.cache: dict[str, str] = json.loads(path.read_text()) if path.exists() else {}
        except ValueError:
            self.cache = {}

    def translate_batch(self, texts: list[str]) -> list[str]:
        missing = list(dict.fromkeys(t for t in texts if t not in self.cache))
        for k in range(0, len(missing), self.STEP):
            part = missing[k:k + self.STEP]
            # Never remember an empty answer: a retry must ask for it again.
            self.cache.update((t, z) for t, z in zip(part, self.inner.translate_batch(part))
                              if z.strip() or not t.strip())
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.cache, ensure_ascii=False))
            tmp.replace(self.path)
        return [self.cache.get(t, "") for t in texts]


DEFAULT_SPEC = "google-dict,google-gtx"


def make_translator(spec: str = DEFAULT_SPEC) -> Translator:
    """`spec` is a comma list: `google-dict`, `google-gtx`, or `translators[:engine]`."""
    chain: list[Translator] = []
    for name in (n.strip() for n in spec.split(",")):
        if name == "google-dict":
            chain.append(GoogleDictTranslator())
        elif name == "google-gtx":
            chain.append(GoogleGtxTranslator())
        elif name.startswith("translators"):
            chain.append(TranslatorsLibTranslator(name.partition(":")[2] or "google"))
        elif name:
            raise ValueError(f"unknown translator {name!r}")
    return FallbackTranslator(chain)
