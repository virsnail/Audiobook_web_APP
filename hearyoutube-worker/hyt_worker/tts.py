"""Chinese speech for videos that have no YouTube Chinese dub (Edge-TTS, free, no key).

All chunk clips are concatenated byte-wise into one CBR MP3 (`zh_tts.mp3`): MP3 frames of
identical parameters can be joined without re-encoding, and a CBR file seeks precisely
by time. Each segment records its [tts_start, tts_end) inside that file.
This is a newly generated file, not an edit of downloaded media (RL1 is about the
downloaded streams).
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import edge_tts

log = logging.getLogger(__name__)

# The AR site's own Edge-TTS voice (backend/app/utils/tts_utils.py::TTSConfig.VOICE), so a video
# without a Chinese dub sounds like the site's audiobooks (author's rule Q19, 2026-12-09).
VOICE = os.environ.get("HYT_TTS_VOICE", "zh-CN-YunyangNeural")
BITRATE = 48_000  # edge-tts default output: audio-24khz-48kbitrate-mono-mp3 (CBR)


async def _synth(text: str, dest: Path) -> None:
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, VOICE).save(str(dest))
            if dest.stat().st_size > 0:
                return
        except Exception as e:  # noqa: BLE001 - network hiccups: retry
            log.warning("edge-tts attempt %d failed: %s", attempt + 1, e)
        await asyncio.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"edge-tts failed for: {text[:40]}")


def synthesize(texts: list[str], out_dir: Path) -> list[tuple[float, float]]:
    """Return (start, end) seconds of every text inside out_dir/zh_tts.mp3."""
    clip_dir = out_dir / "tts_clips"
    clip_dir.mkdir(exist_ok=True)

    async def run() -> None:
        for i, t in enumerate(texts):
            dest = clip_dir / f"{i:05d}.mp3"
            if not dest.exists() or dest.stat().st_size == 0:
                await _synth(t or "。", dest)

    asyncio.run(run())

    offsets: list[tuple[float, float]] = []
    pos = 0
    with open(out_dir / "zh_tts.mp3", "wb") as f:
        for i in range(len(texts)):
            data = (clip_dir / f"{i:05d}.mp3").read_bytes()
            start = pos * 8 / BITRATE
            f.write(data)
            pos += len(data)
            offsets.append((round(start, 3), round(pos * 8 / BITRATE, 3)))
    return offsets
