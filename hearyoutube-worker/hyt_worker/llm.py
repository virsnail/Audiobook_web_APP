"""Optional LLM for ONE thing: the Chinese meaning of a key word as it is used in its segment.

Nothing else in the worker may call an LLM (author's rule, 2026-12-09): segments are translated by
the plain translator chain only. Any OpenAI-compatible chat endpoint works; the defaults and the
model-specific switches are for Groq's free tier. Without HYT_LLM_API_KEY this module is not used.

Three parts:
- `Limits` / `Budget`: what the key may spend. A file counts requests and tokens per model per UTC
  day; one job may use only its share; a per-minute pacer keeps under the minute limits.
- `KeywordGlosser`: packs many words into one small request and parses the answer.
- Whatever the LLM does not answer (no budget, 429, bad answer, time is up) is simply left out:
  the caller gives those words to the plain translators. This module never raises to the pipeline.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

SYSTEM = (
    "You are an English-Chinese dictionary for Chinese learners of English. The input is lines of "
    "English context, each followed by numbered words or phrases taken from that context. For every "
    "number give the meaning the word has in that context, in Simplified Chinese, dictionary style, "
    "at most 8 characters, no pinyin, no English, no explanation. "
    'Answer with one JSON object only: {"1":"…","2":"…"}'
)
BATCH_TOKENS = 3000  # estimated input + expected output of one request (well under the minute limit)
BATCH_WORDS = 150
OUT_PER_WORD = 9  # tokens of `"12":"含义",` (measured by hand on similar answers; see doc/architecture.md)
REASONING_ALLOWANCE = 500  # completion tokens a reasoning model may think with, even at "low"
SHORT_WAIT = 20.0  # a 429 that asks for no more than this many seconds is waited out
_CJK = re.compile(r"[一-鿿]")
_DURATION = re.compile(r"([\d.]+)(ms|h|m|s)")


def estimate_tokens(text: str) -> int:
    """A deliberately high guess (no tokenizer on the NAS): 3.3 ASCII characters or 0.8 other
    characters per token. Real usage is read from every answer and is what the budget counts."""
    plain = sum(1 for c in text if c.isascii())
    return math.ceil(plain / 3.3 + (len(text) - plain) / 0.8)


def parse_duration(value: str | None) -> float | None:
    """Groq's reset headers: "7.66s", "2m59.56s", "1h2m3s", "120ms"; retry-after: plain seconds."""
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    parts = _DURATION.findall(value)
    if not parts:
        return None
    return sum(float(n) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[u] for n, u in parts)


def reasoning_params(model: str, effort: str = "auto") -> dict:
    """Keep hidden "thinking" tokens off the bill (Groq docs, checked 2026-12-09).

    qwen/qwen3.x: `reasoning_effort: "none"` = no reasoning tokens at all. openai/gpt-oss-*: reasoning
    cannot be switched off, "low" is the minimum, and `include_reasoning: false` keeps it out of the
    answer. Other models: send nothing. HYT_LLM_REASONING_EFFORT overrides ("off" = send nothing).
    """
    if effort == "off":
        return {}
    name = model.lower()
    if "gpt-oss" in name:
        return {"reasoning_effort": "low" if effort == "auto" else effort, "include_reasoning": False}
    if "qwen" in name:
        return {"reasoning_effort": "none" if effort == "auto" else effort}
    return {} if effort == "auto" else {"reasoning_effort": effort}


def thinks(model: str, effort: str = "auto") -> bool:
    return reasoning_params(model, effort).get("reasoning_effort") not in (None, "none")


@dataclass(slots=True)
class Limits:
    """Per model. Defaults: Groq free tier for the author's key (2026-12-09)."""
    rpm: int = 30
    rpd: int = 1000
    tpm: int = 8000
    tpd: int = 200_000
    job_share: float = 0.45  # one job may use this part of a day: two jobs a day always fit
    reserve: float = 0.10  # never touched: estimates are rough and Groq counts for itself
    minute_fill: float = 0.9  # the pacer aims at this part of the minute limits

    @classmethod
    def from_env(cls) -> Limits:
        def real(name: str, default: float) -> float:
            try:
                return float(os.environ.get(name, "") or default)
            except ValueError:
                log.warning("%s is not a number, using %s", name, default)
                return default

        def whole(name: str, default: int) -> int:
            return int(real(name, default))

        return cls(whole("HYT_LLM_RPM", 30), whole("HYT_LLM_RPD", 1000), whole("HYT_LLM_TPM", 8000),
                   whole("HYT_LLM_TPD", 200_000), real("HYT_LLM_JOB_SHARE", 0.45), real("HYT_LLM_RESERVE", 0.10))


def _utc_day(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


class Budget:
    """Requests and tokens used per model in the current UTC day, kept in a JSON file.

    {"day": "2026-12-09", "models": {"<model>": {"req": 12, "tok": 30100, "blocked_until": 0}}}
    A new UTC day starts from zero. `blocked_until` is set when the provider says 429 with a long
    wait (its own daily count is ahead of ours): no later job asks again before that time.
    """

    def __init__(self, path: Path | None, limits: Limits | None = None,
                 now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> None:
        self.path, self.limits, self.now, self.sleep = path, limits or Limits(), now, sleep
        self._minute: dict[str, deque[tuple[float, int]]] = {}
        self._hint: dict[str, tuple[int, float]] = {}  # model -> (minute tokens left, reset time) from headers
        self.state: dict = {"day": _utc_day(now()), "models": {}}
        if path and path.exists():
            try:
                self.state = json.loads(path.read_text())
            except ValueError:
                log.warning("LLM budget file is not valid JSON, starting from zero")
        self._roll()

    def _roll(self) -> None:
        today = _utc_day(self.now())
        if self.state.get("day") != today or not isinstance(self.state.get("models"), dict):
            self.state = {"day": today, "models": {}}

    def used(self, model: str) -> dict:
        self._roll()
        return self.state["models"].setdefault(model, {"req": 0, "tok": 0, "blocked_until": 0})

    def save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state))
            tmp.replace(self.path)
        except OSError as e:
            log.warning("could not save the LLM budget file: %s", e)

    def refusal(self, model: str, tokens: int, job: dict) -> str | None:
        """Why this request may not be sent (None = it may). `job` = {"req", "tok"} used by this job."""
        lim, day = self.limits, self.used(model)
        if day["blocked_until"] > self.now():
            return f"provider asked to wait until {_utc_day(day['blocked_until'])} " \
                   f"{datetime.fromtimestamp(day['blocked_until'], timezone.utc):%H:%M} UTC"
        if day["tok"] + tokens > lim.tpd * (1 - lim.reserve) or day["req"] + 1 > lim.rpd * (1 - lim.reserve):
            return f"day budget used up ({day['req']} requests, {day['tok']} tokens today)"
        if job["tok"] + tokens > lim.tpd * lim.job_share or job["req"] + 1 > lim.rpd * lim.job_share:
            return f"this job's share used up ({job['req']} requests, {job['tok']} tokens)"
        if tokens > lim.tpm * lim.minute_fill:
            return f"request of {tokens} tokens is larger than the minute limit allows"
        return None

    def wait_turn(self, model: str, tokens: int) -> float:
        """Sleep until `tokens` more fit into this minute; returns the seconds slept."""
        lim, q = self.limits, self._minute.setdefault(model, deque())
        slept = 0.0
        while True:
            t = self.now()
            while q and q[0][0] <= t - 60:
                q.popleft()
            wait = 0.0
            if q and (sum(n for _, n in q) + tokens > lim.tpm * lim.minute_fill or len(q) + 1 > lim.rpm * lim.minute_fill):
                wait = q[0][0] + 60 - t
            left, reset_at = self._hint.get(model, (lim.tpm, 0.0))
            if left < tokens and reset_at > t:  # the provider's own count says: not yet
                wait = max(wait, reset_at - t)
            if wait <= 0:
                return slept
            wait = min(wait + 0.5, 61.0)
            self.sleep(wait)
            slept += wait
            if left < tokens:
                self._hint.pop(model, None)

    def spent(self, model: str, tokens: int, headers=None, minute_tokens: int | None = None) -> None:
        """Count one request. `tokens` = real usage (or the estimate when the answer never came)."""
        day = self.used(model)
        day["req"] += 1
        day["tok"] += tokens
        self._minute.setdefault(model, deque()).append((self.now(), minute_tokens if minute_tokens is not None else tokens))
        if headers is not None:
            try:  # the provider's count of today's requests wins when it is higher than ours
                limit, left = int(headers["x-ratelimit-limit-requests"]), int(headers["x-ratelimit-remaining-requests"])
                day["req"] = max(day["req"], limit - left)
            except (KeyError, ValueError):
                pass
            try:
                reset = parse_duration(headers.get("x-ratelimit-reset-tokens"))
                self._hint[model] = (int(headers["x-ratelimit-remaining-tokens"]), self.now() + (reset or 60.0))
            except (KeyError, ValueError):
                pass
        self.save()

    def block(self, model: str, seconds: float) -> None:
        self.used(model)["blocked_until"] = self.now() + seconds
        self.save()


class KeywordGlosser:
    """Asks for in-context meanings, many words per request.

    `gloss(groups)`: groups = [(context text, [(key, word as spoken), …]), …] -> {key: meaning}.
    Models are tried in the order given (HYT_LLM_MODEL may be a comma list; each model has its own
    limits at Groq and its own budget here).
    """

    def __init__(self, base_url: str, models: list[str], api_key: str, budget: Budget,
                 usage_path: Path | None = None, effort: str = "auto", timeout: float = 60.0,
                 max_seconds: float = 1200.0) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.models, self.budget, self.effort, self.max_seconds = models, budget, effort, max_seconds
        self.name = "llm:" + "+".join(models)
        self.client = httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})
        self.usage_path = usage_path
        self.job: dict[str, dict] = {}  # model -> {"req", "tok", "in", "out"} used by this job (survives a retry)
        if usage_path and usage_path.exists():
            try:
                self.job = json.loads(usage_path.read_text())
            except ValueError:
                pass
        self._no_extras: set[str] = set()  # models that rejected the reasoning switches
        self._failed: set[str] = set()  # models given up on for this job
        self.words_asked = self.words_answered = 0

    # ---- request building -----------------------------------------------------------------
    @staticmethod
    def render(batch: list[tuple[str, list[tuple[str, str]]]]) -> tuple[str, list[str]]:
        """The user message and the key behind every number (1-based)."""
        lines: list[str] = []
        keys: list[str] = []
        for context, words in batch:
            lines.append(context)
            for key, word in words:
                keys.append(key)
                lines.append(f"{len(keys)} {word}")
        return "\n".join(lines), keys

    def _batches(self, groups: list[tuple[str, list[tuple[str, str]]]]) -> list[list[tuple[str, list[tuple[str, str]]]]]:
        out, cur, size, n = [], [], 0, 0
        for context, words in groups:
            cost = estimate_tokens(context) + sum(estimate_tokens(w) + 2 + OUT_PER_WORD for _, w in words)
            if cur and (size + cost > BATCH_TOKENS - estimate_tokens(SYSTEM) or n + len(words) > BATCH_WORDS):
                out.append(cur)
                cur, size, n = [], 0, 0
            cur.append((context, words))
            size += cost
            n += len(words)
        if cur:
            out.append(cur)
        return out

    def body(self, model: str, user: str, n_words: int) -> dict:
        max_out = math.ceil(n_words * OUT_PER_WORD * 1.4) + 60 + (REASONING_ALLOWANCE if thinks(model, self.effort) else 0)
        body = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "max_completion_tokens": max_out,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        }
        if model not in self._no_extras:
            body |= reasoning_params(model, self.effort)
        return body

    # ---- one batch ------------------------------------------------------------------------
    def _job(self, model: str) -> dict:
        return self.job.setdefault(model, {"req": 0, "tok": 0, "in": 0, "out": 0})

    def _count(self, model: str, tokens: int, headers=None, tin: int = 0, tout: int = 0, minute: int | None = None) -> None:
        self.budget.spent(model, tokens, headers, minute)
        j = self._job(model)
        j["req"] += 1
        j["tok"] += tokens
        j["in"] += tin
        j["out"] += tout
        if self.usage_path:
            try:
                self.usage_path.write_text(json.dumps(self.job))
            except OSError:
                pass

    def _ask(self, model: str, user: str, keys: list[str]) -> dict[str, str] | None:
        """One batch with one model. None = this model is done for the job (try the next one)."""
        est_in = estimate_tokens(SYSTEM) + estimate_tokens(user) + 20
        short_waits = errors = 0
        while True:
            body = self.body(model, user, len(keys))
            expected = est_in + len(keys) * OUT_PER_WORD + (REASONING_ALLOWANCE // 2 if thinks(model, self.effort) else 0)
            reserved = est_in + body["max_completion_tokens"]  # what the provider may book against the minute
            if why := self.budget.refusal(model, max(expected, 1), self._job(model)):
                log.info("%s: not asking, %s", model, why)
                return None
            self.budget.wait_turn(model, reserved)
            try:
                r = self.client.post(self.url, json=body)
            except httpx.HTTPError as e:
                self._count(model, expected)  # it may have been processed: count it
                errors += 1
                log.warning("%s: request failed (%s)", model, type(e).__name__)
                if errors > 1:
                    return None
                continue
            if r.status_code == 429:
                self._count(model, 0, r.headers)
                wait = parse_duration(r.headers.get("retry-after"))
                if wait is not None and wait <= SHORT_WAIT and short_waits < 2:
                    short_waits += 1
                    log.info("%s: 429, waiting %.0f s as asked", model, wait)
                    self.budget.sleep(wait + 0.5)
                    continue
                self.budget.block(model, wait if wait is not None else 3600.0)
                log.warning("%s: 429 (retry-after %s): not used again before that", model, r.headers.get("retry-after"))
                return None
            if r.status_code == 400 and model not in self._no_extras and reasoning_params(model, self.effort):
                self._count(model, 0, r.headers)
                self._no_extras.add(model)  # an endpoint that does not know the reasoning switches
                log.warning("%s: HTTP 400, retrying without the reasoning parameters", model)
                continue
            if r.status_code >= 400:
                self._count(model, 0, r.headers)
                errors += 1
                log.warning("%s: HTTP %s", model, r.status_code)
                if errors > 1 or r.status_code in (401, 403, 404, 413):
                    return None
                continue
            try:
                data = r.json()
                usage = data.get("usage") or {}
                tin, tout = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
            except (ValueError, AttributeError, TypeError):
                data, tin, tout = None, 0, 0
            self._count(model, tin + tout or expected, r.headers, tin, tout)
            try:
                if data is None:
                    raise ValueError("no JSON body")
                text = data["choices"][0]["message"]["content"] or ""
                m = re.search(r"\{.*\}", text, re.S)  # some models wrap JSON in prose or fences
                answer = json.loads(m.group(0) if m else text)
                if not isinstance(answer, dict):
                    raise ValueError("not a JSON object")
            except (ValueError, KeyError, IndexError, TypeError) as e:
                errors += 1
                log.warning("%s: unusable answer (%s)", model, type(e).__name__)
                if errors > 1:
                    return None
                continue
            out: dict[str, str] = {}
            for num, zh in answer.items():
                zh = _clean(zh)
                if str(num).strip().isdigit() and 1 <= int(num) <= len(keys) and zh:
                    out[keys[int(num) - 1]] = zh
            log.info("%s: %d of %d meanings, %d + %d tokens (estimated %d)", model, len(out), len(keys), tin, tout, expected)
            return out

    # ---- the job --------------------------------------------------------------------------
    def gloss(self, groups: list[tuple[str, list[tuple[str, str]]]],
              on_batch: Callable[[dict[str, str]], None] | None = None,
              progress: Callable[[str], None] | None = None) -> dict[str, str]:
        result: dict[str, str] = {}
        started = self.budget.now()
        batches = self._batches(groups)
        for n, batch in enumerate(batches, 1):
            if self.budget.now() - started > self.max_seconds:
                log.warning("key word LLM: time is up after %d of %d requests", n - 1, len(batches))
                break
            user, keys = self.render(batch)
            self.words_asked += len(keys)
            got = None
            for model in self.models:
                if model in self._failed:
                    continue
                if progress:
                    progress(f"Key word meanings {n}/{len(batches)} ({model})｜关键词释义 {n}/{len(batches)}")
                got = self._ask(model, user, keys)
                if got is not None:
                    break
                self._failed.add(model)
            if got is None:
                log.warning("key word LLM: no model left for this job; the plain translators do the rest")
                break
            self.words_answered += len(got)
            result |= got
            if on_batch and got:
                on_batch(got)
        log.info("key word LLM usage: %s", json.dumps(self.usage_summary()))
        return result

    def usage_summary(self) -> dict:
        """For the log and the package: numbers only, never the key."""
        out: dict = {"asked": self.words_asked, "answered": self.words_answered, "models": {}}
        lim = self.budget.limits
        for model in self.models:
            j, day = self._job(model), self.budget.used(model)
            out["models"][model] = {
                "job_requests": j["req"], "job_tokens": j["tok"], "job_in": j["in"], "job_out": j["out"],
                "day_requests": day["req"], "day_tokens": day["tok"],
                "day_tokens_left": max(0, int(lim.tpd * (1 - lim.reserve)) - day["tok"]),
            }
        return out


def _clean(zh) -> str:
    """A usable meaning: Chinese, short. Anything else is dropped (the plain translator fills in)."""
    if not isinstance(zh, str):
        return ""
    zh = zh.strip().strip("。.；;，, ")
    if len(zh) > 16:  # the model explained instead of defining: keep the first alternative
        zh = re.split(r"[；;，,（(。]", zh)[0].strip()
    return zh if zh and len(zh) <= 16 and _CJK.search(zh) else ""


def glosser_from_env(state_dir: Path, work: Path) -> KeywordGlosser | None:
    """The key word LLM, only when HYT_LLM_API_KEY is set (the key is never logged or stored)."""
    key = os.environ.get("HYT_LLM_API_KEY", "").strip()
    base = os.environ.get("HYT_LLM_BASE_URL", "").strip()
    models = [m.strip() for m in os.environ.get("HYT_LLM_MODEL", "").split(",") if m.strip()]
    if not (key and base and models):
        return None
    try:
        max_seconds = float(os.environ.get("HYT_LLM_MAX_MINUTES", "") or 20) * 60
    except ValueError:
        max_seconds = 1200.0
    return KeywordGlosser(base, models, key, Budget(state_dir / "llm_budget.json", Limits.from_env()),
                          usage_path=work / "llm_usage.json",
                          effort=os.environ.get("HYT_LLM_REASONING_EFFORT", "").strip() or "auto",
                          max_seconds=max_seconds)
