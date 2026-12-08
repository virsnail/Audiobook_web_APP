"""Turn one YouTube URL into the HearYoutube package (segments.json + untouched media)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .captions import parse_json3
from .download import Downloaded, download_all
from .keywords import KeywordPicker
from .segment import chunk_bounds, chunk_text, group_chunks, split_sentences
from .llm import LlmLesson
from .qc import check_english, check_tts
from .translate import Translator

log = logging.getLogger(__name__)

SCHEMA = 1
Progress = Callable[[str, str], None]


def _zh_caption_texts(path: Path, bounds: list[tuple[float, float]]) -> list[str]:
    """YouTube's own Chinese captions, assigned to the chunk they overlap most."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out: list[list[str]] = [[] for _ in bounds]
    j = 0
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs or "tStartMs" not in ev:
            continue
        text = "".join(s.get("utf8", "") for s in segs).replace("\n", "").strip()
        if not text:
            continue
        s0 = ev["tStartMs"] / 1000
        s1 = s0 + ev.get("dDurationMs", 0) / 1000
        while j < len(bounds) - 1 and bounds[j][1] <= s0:
            j += 1
        best, best_ov = None, 0.0
        for k in range(max(0, j - 1), min(len(bounds), j + 3)):
            ov = min(s1, bounds[k][1]) - max(s0, bounds[k][0])
            if ov > best_ov:
                best, best_ov = k, ov
        if best is not None:
            out[best].append(text)
    return ["".join(x) for x in out]


def build_package(
    url: str,
    work: Path,
    translator: Translator,
    nltk_dir: Path,
    max_height: int = 480,
    js_runtimes: dict | None = None,
    progress: Progress = lambda stage, msg: None,
    llm: LlmLesson | None = None,
) -> dict:
    progress("downloading", "Downloading video, audio and captions｜下载视频、音频和字幕")
    dl: Downloaded = download_all(url, work, max_height=max_height, js_runtimes=js_runtimes)

    progress("segmenting", "Splitting captions into meaning chunks｜按语义切分字幕")
    words = parse_json3(work / "en.json3")
    duration = dl.duration or (words[-1].end if words else 0.0)
    checks = check_english(work, duration, words)  # Q19: no usable English audio/captions -> job fails
    chunks = group_chunks(split_sentences(words))
    bounds = chunk_bounds(chunks, duration)
    en_texts = [chunk_text(c) for c in chunks]

    progress("keywords", "Picking key words｜提取关键词")
    picker = KeywordPicker(nltk_dir)
    kws = [picker.pick(t) for t in en_texts]

    # 1) Optional LLM: translation + in-context keyword meanings. 2) Whatever it did not finish
    # goes through the plain translator chain (keywords then get dictionary-style meanings).
    lesson: list[dict | None] = [None] * len(en_texts)
    if llm is not None:
        progress("translating", f"Translating {len(chunks)} chunks ({llm.name})｜翻译 {len(chunks)} 段")
        lesson = llm.run(en_texts, [[k.word for k in ks] for ks in kws])
    missing = [i for i, x in enumerate(lesson) if x is None]
    zh_texts = [x["zh"] if x else "" for x in lesson]
    names = [translator.name] + ([llm.name] if llm is not None and len(missing) < len(lesson) else [])
    if missing:
        progress("translating", f"Translating {len(missing)} chunks ({translator.name})｜翻译 {len(missing)} 段")
        for i, zh in zip(missing, translator.translate_batch([en_texts[i] for i in missing])):
            zh_texts[i] = zh
    # Never ship a lesson with holes: fail (retryable; the translation cache keeps finished chunks).
    if blank := [i for i, (en, zh) in enumerate(zip(en_texts, zh_texts)) if en.strip() and not zh.strip()]:
        raise RuntimeError(f"{len(blank)} chunks still untranslated (first: #{blank[0]})｜{len(blank)} 段未翻译")

    need = sorted({k.lemma for i, ks in enumerate(kws) for k in ks
                   if not (lesson[i] and lesson[i]["kw"].get(k.word.lower()))})
    lemma_zh = dict(zip(need, translator.translate_batch(need))) if need else {}
    for i, ks in enumerate(kws):
        for k in ks:
            k.zh = (lesson[i]["kw"].get(k.word.lower()) if lesson[i] else "") or lemma_zh.get(k.lemma, "")

    zh_yt = _zh_caption_texts(work / "zh.json3", bounds) if dl.has_zh_captions else None

    tts_offsets = None
    if not dl.has_zh_audio:
        progress("tts", f"No Chinese dub ({dl.zh_audio_note}): generating Chinese speech"
                        f"｜无中文配音，用 Edge-TTS 生成中文语音")
        from .tts import BITRATE, VOICE, synthesize

        tts_offsets = synthesize(zh_texts, work)
        checks |= check_tts(work / "zh_tts.mp3", tts_offsets, len(chunks), BITRATE)
        checks["zh_tts_voice"] = VOICE
    checks["zh_audio"] = "youtube dub" if dl.has_zh_audio else f"edge-tts ({dl.zh_audio_note})"
    checks["zh_captions"] = "youtube" if dl.has_zh_captions else f"none ({dl.zh_captions_note})"

    segments = []
    for i, c in enumerate(chunks):
        seg = {
            "i": i,
            "start": bounds[i][0],
            "end": bounds[i][1],
            "en": en_texts[i],
            "zh": zh_texts[i],
            "kw": [k.to_json() for k in kws[i]],
        }
        if zh_yt is not None and zh_yt[i]:
            seg["zh_yt"] = zh_yt[i]
        if tts_offsets:
            seg["tts"] = list(tts_offsets[i])
        segments.append(seg)

    files = {
        "video": "video.mp4",
        "en": "en.m4a",
        "zh": "zh.m4a" if dl.has_zh_audio else "zh_tts.mp3",
        "thumb": "thumb.jpg" if (work / "thumb.jpg").exists() else None,
        "captions_en": "en.json3",
        "captions_zh": "zh.json3" if dl.has_zh_captions else None,
    }
    package = {
        "schema": SCHEMA,
        "video_id": dl.video_id,
        "source_url": url,
        "title": dl.title,
        "channel": dl.channel,
        "duration": duration,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "translator": "+".join(reversed(names)),
        "zh_audio": "dub" if dl.has_zh_audio else "tts",
        "en_captions": dl.en_caption_kind,
        "checks": checks,
        "files": files,
        "segments": segments,
    }
    (work / "segments.json").write_text(json.dumps(package, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return package


def upload_files(package: dict) -> list[str]:
    """Files to upload, segments.json last (the backend treats it as the commit marker)."""
    names = [n for n in package["files"].values() if n]
    return names + ["segments.json"]
