"""Self-test of the two outside services a job depends on, run in a fresh interpreter after a
package upgrade (upgrade.py), so it exercises the versions now on disk.

  python -m hyt_worker.selftest     prints one JSON line; exit 0 = nothing failed

tts:        Edge-TTS speaks one short sentence and the result is exactly the MP3 format the
            player relies on (tts.py BITRATE, constant bitrate; qc.py::mp3_format).
translate:  the default Google chain translates one sentence into Chinese. A rate limit is
            reported as "skipped": upgrading cannot fix it and the job handles it itself.
"""

from __future__ import annotations

import asyncio
import json
import sys
from importlib.metadata import version


def _tts() -> str:
    import edge_tts

    from .qc import mp3_format
    from .tts import BITRATE, VOICE

    async def run() -> bytes:
        out = b""
        async for chunk in edge_tts.Communicate("你好，这是一次自检。", VOICE).stream():
            if chunk["type"] == "audio":
                out += chunk["data"]
        return out

    data = asyncio.run(asyncio.wait_for(run(), 60))
    br, sr = mp3_format(data)
    if br != BITRATE:
        return f"fail: Edge-TTS now returns {br} bit/s {sr} Hz, the player needs {BITRATE} bit/s CBR"
    return f"ok ({len(data)} bytes, {br // 1000} kbit/s, {sr} Hz, {VOICE})"


def _translate() -> str:
    from .translate import DEFAULT_SPEC, RateLimited, make_translator

    try:
        zh = make_translator(DEFAULT_SPEC).translate_batch(["Good morning, everyone."])[0]
    except RateLimited as e:
        return f"skipped: rate limited ({e})"
    if not any("一" <= ch <= "鿿" for ch in zh or ""):
        return f"fail: no Chinese in the answer {zh!r}"
    return f"ok ({zh})"


def run() -> dict:
    result = {}
    for name, fn in (("tts", _tts), ("translate", _translate)):
        try:
            result[name] = fn()
        except Exception as e:  # noqa: BLE001 - report, do not crash: the caller decides
            result[name] = f"fail: {type(e).__name__}: {str(e)[:300]}"
    result["versions"] = {p: version(p) for p in ("edge-tts", "httpx", "certifi", "aiohttp")}
    return result


if __name__ == "__main__":
    r = run()
    print(json.dumps(r, ensure_ascii=False))
    sys.exit(1 if any(str(v).startswith("fail") for v in r.values()) else 0)
