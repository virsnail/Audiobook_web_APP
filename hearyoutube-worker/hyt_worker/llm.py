"""Optional LLM lesson writer: chunk translation plus in-context meanings of the key words.

Any OpenAI-compatible chat endpoint works (Groq, Gemini's OpenAI endpoint, OpenRouter …); pick one
with HYT_LLM_BASE_URL / HYT_LLM_MODEL / HYT_LLM_API_KEY. Without a key the worker never uses it.
Each batch is cached in the job's work folder like CachedTranslator, so a retry resumes. A batch
that fails is left as None and the pipeline fills it with the plain translator chain instead.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

SYSTEM = (
    "You help Chinese speakers learn English from podcast transcripts. For every item, translate "
    "`en` into natural, fluent Simplified Chinese (keep the speaker turn marker '— ' if present), and "
    "give the meaning of each word in `kw` exactly as it is used in that item, in at most 8 Chinese "
    "characters. Reply with JSON only, no prose: "
    '{"items": [{"id": <id>, "zh": "<translation>", "kw": {"<word>": "<meaning>"}}]}'
)


class LlmLesson:
    def __init__(self, base_url: str, model: str, api_key: str, cache_path: Path,
                 batch: int = 20, pause: float = 8.0, timeout: float = 120.0) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.batch, self.pause = model, batch, pause
        self.name = f"llm:{model}"
        self.client = httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})
        self.path = cache_path
        try:
            self.cache: dict[str, dict] = json.loads(cache_path.read_text()) if cache_path.exists() else {}
        except ValueError:
            self.cache = {}

    def _ask(self, items: list[dict]) -> dict[int, dict]:
        body = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps({"items": items}, ensure_ascii=False)}],
        }
        for _ in range(3):
            r = self.client.post(self.url, json=body)
            if r.status_code == 429:  # honour the provider's own wait, briefly; then give up
                wait = min(float(r.headers.get("retry-after", 20) or 20), 60)
                log.warning("%s: 429, waiting %ss", self.name, wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"] or ""
            m = re.search(r"\{.*\}", text, re.S)  # some models wrap JSON in prose or fences
            data = json.loads(m.group(0) if m else text)
            return {int(x["id"]): x for x in data.get("items", []) if isinstance(x, dict) and "id" in x}
        raise RuntimeError(f"{self.name}: still rate limited")

    def run(self, en_texts: list[str], kw_words: list[list[str]]) -> list[dict | None]:
        """One result per chunk: {"zh": str, "kw": {word: meaning}} or None when it failed."""
        todo = [i for i, t in enumerate(en_texts) if t not in self.cache]
        failed = False
        for k in range(0, len(todo), self.batch):
            if failed:
                break
            part = todo[k:k + self.batch]
            items = [{"id": i, "en": en_texts[i], "kw": kw_words[i]} for i in part]
            try:
                got = self._ask(items)
            except Exception as e:  # noqa: BLE001 - any failure: leave the rest to the fallback
                log.warning("%s failed, the rest goes to the plain translators: %s", self.name, e)
                failed = True
                continue
            for i in part:
                x = got.get(i)
                if x and isinstance(x.get("zh"), str) and x["zh"].strip():
                    kw = x.get("kw")
                    kw = kw if isinstance(kw, dict) else {}
                    self.cache[en_texts[i]] = {"zh": x["zh"].strip(),
                                               "kw": {str(w).lower(): str(v) for w, v in kw.items()}}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.cache, ensure_ascii=False))
            tmp.replace(self.path)
            time.sleep(self.pause)
        return [self.cache.get(t) for t in en_texts]
