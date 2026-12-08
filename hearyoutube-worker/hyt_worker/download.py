"""Download one YouTube video as separate, untouched streams.

Output files (names are part of the contract with the backend, see docs/contracts.md):
  video.mp4   picture only, H.264 at most MAX_HEIGHT (no audio)
  en.m4a      original English audio (AAC)
  zh.m4a      YouTube's Simplified-Chinese dubbed audio, if the video has one
  en.json3    English captions (ASR `en-orig`, else manual `en`)
  zh.json3    YouTube's Chinese captions, if YouTube serves them (often HTTP 429: optional)
  thumb.jpg   thumbnail

Streams are stored exactly as YouTube serves them: no re-encoding, cutting or remuxing
(red line RL1: media files are never altered; all repetition is player logic).
"""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import yt_dlp
from yt_dlp.utils import DownloadError as YtDlpError

log = logging.getLogger(__name__)

ZH_LANGS = ("zh-Hans", "zh-CN", "zh")


@dataclass(slots=True)
class Downloaded:
    video_id: str
    title: str
    channel: str
    duration: float
    has_zh_audio: bool
    en_caption_kind: str  # "asr" | "manual"
    has_zh_captions: bool


class DownloadError(RuntimeError):
    pass


def _base_opts(js_runtimes: dict | None) -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 10,
        "socket_timeout": 30,
        "sleep_interval_requests": 1,
        "remote_components": ["ejs:github"],
    }
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
    return opts


def _is_audio_only(f: dict) -> bool:
    return f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")


def _pick_audio(formats: list[dict], want_zh: bool) -> dict | None:
    cands = [f for f in formats if _is_audio_only(f) and f.get("ext") == "m4a"]
    if want_zh:
        cands = [f for f in cands if (f.get("language") or "") in ZH_LANGS]
    else:
        orig = [f for f in cands if "original" in (f.get("format_note") or "").lower()]
        en = [f for f in cands if (f.get("language") or "").startswith("en")]
        cands = orig or en or [f for f in cands if not f.get("language")] or cands
    cands = [f for f in cands if "drc" not in str(f.get("format_id"))] or cands
    # m4a 128k (itag 140) is the sweet spot; take the highest bitrate <= 160k.
    cands.sort(key=lambda f: ((f.get("abr") or 0) <= 160, f.get("abr") or 0), reverse=True)
    return cands[0] if cands else None


def _pick_video(formats: list[dict], max_height: int) -> dict | None:
    vids = [
        f for f in formats
        if f.get("acodec") in (None, "none") and f.get("vcodec") not in (None, "none")
        and (f.get("height") or 0) <= max_height and f.get("ext") == "mp4"
        and str(f.get("vcodec", "")).startswith("avc1")
        and f.get("protocol", "https") in ("https", "http")
    ]
    vids.sort(key=lambda f: ((f.get("height") or 0), (f.get("tbr") or 0)), reverse=True)
    return vids[0] if vids else None


def _fetch(url: str, fmt: dict, dest: Path, base: dict) -> None:
    tmp_tpl = str(dest.with_suffix(".part-dl")) + ".%(ext)s"
    opts = {**base, "format": fmt["format_id"], "outtmpl": tmp_tpl}
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    produced = list(dest.parent.glob(dest.with_suffix(".part-dl").name + ".*"))
    produced = [p for p in produced if not p.name.endswith((".part", ".ytdl"))]
    if not produced:
        raise DownloadError(f"format {fmt['format_id']} produced no file")
    produced[0].replace(dest)


def _fetch_caption(url: str, lang: str, auto: bool, dest: Path, base: dict, tries: int = 3) -> bool:
    for attempt in range(tries):
        opts = {
            **base,
            "skip_download": True,
            "writesubtitles": not auto,
            "writeautomaticsub": auto,
            "subtitleslangs": [lang],
            "subtitlesformat": "json3",
            "outtmpl": str(dest.parent / "cap"),
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except YtDlpError as e:
            log.warning("caption %s (auto=%s) attempt %d failed: %s", lang, auto, attempt + 1, e)
        got = dest.parent / f"cap.{lang}.json3"
        if got.exists() and got.stat().st_size > 0:
            got.replace(dest)
            return True
        time.sleep(20 * (attempt + 1))  # YouTube answers 429 to quick repeats
    return False


def probe(url: str, js_runtimes: dict | None = None) -> dict:  # type: ignore[return]
    with yt_dlp.YoutubeDL({**_base_opts(js_runtimes), "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise DownloadError("no video info")
    return info


def download_all(url: str, out: Path, max_height: int = 480, js_runtimes: dict | None = None) -> Downloaded:
    out.mkdir(parents=True, exist_ok=True)
    base = _base_opts(js_runtimes)
    info = probe(url, js_runtimes)
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise DownloadError("live streams are not supported")
    formats = info.get("formats") or []

    video = _pick_video(formats, max_height)
    en_audio = _pick_audio(formats, want_zh=False)
    zh_audio = _pick_audio(formats, want_zh=True)
    if not video or not en_audio:
        raise DownloadError("no suitable H.264 video or English m4a audio stream")

    jobs = [(video, out / "video.mp4"), (en_audio, out / "en.m4a")]
    if zh_audio:
        jobs.append((zh_audio, out / "zh.m4a"))
    for fmt, dest in jobs:
        if dest.exists() and dest.stat().st_size > 0:
            continue  # resumed job
        log.info("downloading %s -> %s", fmt["format_id"], dest.name)
        _fetch(url, fmt, dest, base)

    # Captions: ASR first (word timings), then manual English.
    en_kind = ""
    en_cap = out / "en.json3"
    auto_caps = info.get("automatic_captions") or {}
    manual_caps = info.get("subtitles") or {}
    if en_cap.exists():
        en_kind = "asr"
    elif "en-orig" in auto_caps and _fetch_caption(url, "en-orig", True, en_cap, base):
        en_kind = "asr"
    else:
        for lang in [k for k in manual_caps if k.startswith("en")]:
            if _fetch_caption(url, lang, False, en_cap, base):
                en_kind = "manual"
                break
        else:
            if "en" in auto_caps and _fetch_caption(url, "en", True, en_cap, base):
                en_kind = "asr"
    if not en_kind:
        raise DownloadError("no English captions")

    zh_cap = out / "zh.json3"
    has_zh_caps = zh_cap.exists()
    if not has_zh_caps:
        manual_zh = [k for k in manual_caps if k in ZH_LANGS or k.startswith("zh-Hans")]
        if manual_zh:
            has_zh_caps = _fetch_caption(url, manual_zh[0], False, zh_cap, base, tries=2)
        elif "zh-Hans" in auto_caps:
            has_zh_caps = _fetch_caption(url, "zh-Hans", True, zh_cap, base, tries=2)

    thumb = out / "thumb.jpg"
    if not thumb.exists():
        try:
            with yt_dlp.YoutubeDL({**base, "skip_download": True, "writethumbnail": True,
                                   "outtmpl": str(out / "thumbsrc")}) as ydl:
                ydl.download([url])
            src = next((p for p in out.glob("thumbsrc.*")), None)
            if src:
                if src.suffix.lower() in (".jpg", ".jpeg"):
                    src.replace(thumb)
                elif shutil.which("ffmpeg"):
                    import subprocess
                    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), str(thumb)],
                                   check=False, timeout=60)
                    src.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001 - a missing thumbnail must not fail the job
            log.warning("thumbnail failed: %s", e)

    return Downloaded(
        video_id=info["id"],
        title=info.get("title") or info["id"],
        channel=info.get("channel") or info.get("uploader") or "",
        duration=float(info.get("duration") or 0),
        has_zh_audio=(out / "zh.m4a").exists(),
        en_caption_kind=en_kind,
        has_zh_captions=has_zh_caps,
    )
