"""Quality gate for every package (author's rule Q19, 2026-12-09).

English audio and English captions are mandatory: if either is missing or broken the job fails
with the reason. Chinese audio and captions are not checked here: download.py tries YouTube's
three times and the pipeline falls back to Edge-TTS speech and machine translation.
The generated Chinese speech is checked frame by frame, because the player seeks inside
zh_tts.mp3 by time and that is only exact for one constant bitrate (see tts.py).
"""

from __future__ import annotations

import struct
from pathlib import Path

from .captions import Word

MIN_CAPTION_COVER = 0.3  # captions that stop before 30 % of the video mean a broken download
AUDIO_TOLERANCE = 5.0  # seconds, or 2 % of the video, whichever is larger


class QualityError(RuntimeError):
    pass


def mp4_duration(path: Path) -> float | None:
    """Duration from the MP4 `moov/mvhd` box; None when the file has no readable one."""
    def boxes(f, end: int):
        while f.tell() + 8 <= end:
            start = f.tell()
            size, kind = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            elif size == 0:
                size = end - start
            if size < 8:
                return
            yield kind, start, size
            f.seek(start + size)

    try:
        with open(path, "rb") as f:
            total = path.stat().st_size
            for kind, start, size in boxes(f, total):
                if kind != b"moov":
                    continue
                f.seek(start + 8)
                for sub, s2, _ in boxes(f, start + size):
                    if sub != b"mvhd":
                        continue
                    f.seek(s2 + 8)
                    version = f.read(1)[0]
                    f.read(3)
                    if version == 1:
                        _, _, scale, dur = struct.unpack(">QQIQ", f.read(28))
                    else:
                        _, _, scale, dur = struct.unpack(">IIII", f.read(16))
                    return dur / scale if scale and dur else None
    except (OSError, struct.error, IndexError):
        return None
    return None


def check_english(work: Path, duration: float, words: list[Word]) -> dict:
    """Raise QualityError unless the English audio and captions are usable; return the facts."""
    audio = work / "en.m4a"
    if not audio.exists() or audio.stat().st_size == 0:
        raise QualityError("English audio is missing｜缺少英文音频")
    seconds = mp4_duration(audio)
    if seconds is None:
        if duration and audio.stat().st_size < duration * 2000:  # under 16 kbit/s: truncated
            raise QualityError(f"English audio is truncated ({audio.stat().st_size} bytes for "
                               f"{duration:.0f} s)｜英文音频不完整")
    elif duration and abs(seconds - duration) > max(AUDIO_TOLERANCE, 0.02 * duration):
        raise QualityError(f"English audio lasts {seconds:.0f} s but the video {duration:.0f} s"
                           f"｜英文音频时长与视频不符")
    if not words:
        raise QualityError("English captions contain no words｜英文字幕为空")
    last = words[-1].end
    if duration and last < MIN_CAPTION_COVER * duration:
        raise QualityError(f"English captions stop at {last:.0f} s of {duration:.0f} s"
                           f"｜英文字幕不完整")
    return {"en_audio_s": round(seconds, 1) if seconds else None, "en_words": len(words),
            "en_captions_end_s": round(last, 1)}


# MPEG audio frame header -> (version, layer, bitrate, sample rate, frame length)
_BITRATES = {  # kbit/s by (MPEG-1?, index), layer III only
    True: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    False: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _frame(h: bytes) -> tuple[int, int, int] | None:
    """(bitrate, sample_rate, length) of a layer III frame header, or None."""
    if len(h) < 4 or h[0] != 0xFF or (h[1] & 0xE0) != 0xE0:
        return None
    ver, layer = (h[1] >> 3) & 3, (h[1] >> 1) & 3
    br_i, sr_i, pad = h[2] >> 4, (h[2] >> 2) & 3, (h[2] >> 1) & 1
    if ver == 1 or layer != 1 or br_i in (0, 15) or sr_i == 3:
        return None
    mpeg1 = ver == 3
    br = _BITRATES[mpeg1][br_i] * 1000
    sr = _RATES[ver][sr_i]
    return br, sr, (144 if mpeg1 else 72) * br // sr + pad


def mp3_format(data: bytes) -> tuple[int, int]:
    """(bitrate, sample_rate) when every byte is a frame of one constant bitrate; else QualityError."""
    if data[:3] == b"ID3":
        raise QualityError("speech file starts with an ID3 tag｜语音文件带 ID3 标签")
    pos, fmt = 0, None
    while pos < len(data):
        fr = _frame(data[pos:pos + 4])
        if fr is None:
            raise QualityError(f"speech file is not plain MP3 frames at byte {pos}｜语音文件格式异常")
        if fmt is None:
            fmt = fr[:2]
        elif fr[:2] != fmt:
            raise QualityError(f"speech file changes bitrate at byte {pos}｜语音文件不是恒定码率")
        pos += fr[2]
    if fmt is None:
        raise QualityError("speech file is empty｜语音文件为空")
    return fmt


def check_tts(path: Path, offsets: list[tuple[float, float]], n: int, bitrate: int) -> dict:
    """The generated speech must be what the player expects: one CBR MP3 whose segment ranges
    tile the whole file (start = previous end, last end = file length)."""
    data = path.read_bytes()
    br, sr = mp3_format(data)
    if br != bitrate:
        raise QualityError(f"speech is {br} bit/s, expected {bitrate}｜语音码率不符")
    if len(offsets) != n:
        raise QualityError(f"{len(offsets)} speech ranges for {n} segments｜语音段数不符")
    prev = 0.0
    for i, (a, b) in enumerate(offsets):
        if abs(a - prev) > 0.002 or b <= a:
            raise QualityError(f"speech range #{i} is broken｜第 {i} 段语音区间异常")
        prev = b
    length = len(data) * 8 / bitrate
    if abs(prev - length) > 0.002:
        raise QualityError(f"speech ranges end at {prev} s, file lasts {length:.3f} s｜语音区间与文件时长不符")
    return {"zh_tts_s": round(length, 1), "zh_tts_bitrate": br, "zh_tts_rate": sr}
