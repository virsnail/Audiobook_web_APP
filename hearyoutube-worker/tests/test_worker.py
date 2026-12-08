"""Unit tests for caption parsing, segmentation, format picking and translation batching."""

import json
from pathlib import Path

from hyt_worker.captions import parse_json3
from hyt_worker.download import _pick_audio, _pick_video
from hyt_worker.segment import (
    MAX_SECONDS, MAX_SENTENCES, chunk_bounds, chunk_text, group_chunks, split_sentences,
)
from hyt_worker.captions import Word
from hyt_worker.translate import FallbackTranslator, _batches


def _json3(tmp: Path, events: list[dict]) -> Path:
    p = tmp / "c.json3"
    p.write_text(json.dumps({"events": events}))
    return p


def test_parse_json3_word_offsets_speaker_marks_and_sound_tags(tmp_path):
    p = _json3(tmp_path, [
        {"tStartMs": 1000, "dDurationMs": 3000, "segs": [
            {"utf8": ">> Do"}, {"utf8": " you", "tOffsetMs": 200}, {"utf8": " [music]", "tOffsetMs": 400},
            {"utf8": " believe?", "tOffsetMs": 600}]},
        {"tStartMs": 2000, "dDurationMs": 100, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 4000, "dDurationMs": 2000, "segs": [
            {"utf8": "[clears"}, {"utf8": " throat]", "tOffsetMs": 100}, {"utf8": " Yes.", "tOffsetMs": 300}]},
    ])
    words = parse_json3(p)
    assert [w.text for w in words] == ["Do", "you", "believe?", "Yes."]
    assert words[0].speaker_change and not words[1].speaker_change
    assert words[1].start == 1.2
    assert all(w.end > w.start for w in words)


def test_manual_captions_spread_words_over_the_event(tmp_path):
    p = _json3(tmp_path, [{"tStartMs": 0, "dDurationMs": 2000, "segs": [{"utf8": "one two three four"}]}])
    words = parse_json3(p)
    assert [round(w.start, 2) for w in words] == [0.0, 0.5, 1.0, 1.5]


def _words(text: str, t0: float = 0.0, step: float = 0.4) -> list[Word]:
    out = []
    for i, tok in enumerate(text.split()):
        out.append(Word(tok, t0 + i * step, t0 + i * step + step))
    return out


def test_sentences_respect_abbreviations_and_decimals():
    s = split_sentences(_words("Dr. Smith paid 3.5 dollars. Then he left."))
    assert [x.text for x in s] == ["Dr. Smith paid 3.5 dollars.", "Then he left."]


def test_chunks_hold_1_to_5_sentences_and_respect_max_length():
    text = " ".join(f"This is sentence number {i} here." for i in range(40))
    chunks = group_chunks(split_sentences(_words(text)))
    assert all(1 <= len(c.sentences) <= MAX_SENTENCES for c in chunks)
    assert all(c.end - c.start <= MAX_SECONDS + 1 for c in chunks)
    # Every word ends up in exactly one chunk, in order.
    assert " ".join(c.text for c in chunks) == text


def test_speaker_change_starts_a_new_chunk():
    ws = _words("I think this is a really good point to make. Absolutely right about that one.")
    ws[10].speaker_change = True  # "Absolutely"
    chunks = group_chunks(split_sentences(ws))
    assert len(chunks) == 2
    assert chunks[1].text.startswith("Absolutely")


def test_long_pause_starts_a_new_chunk():
    ws = _words("We talked about the market today.") + _words("Now something else entirely here.", t0=10)
    assert len(group_chunks(split_sentences(ws))) == 2


def test_bounds_never_overlap_and_stay_inside_the_video():
    text = " ".join(f"Sentence number {i} is here." for i in range(30))
    chunks = group_chunks(split_sentences(_words(text, t0=1.0)))
    b = chunk_bounds(chunks, duration=chunks[-1].end + 0.1)
    for (s0, e0), (s1, _e1) in zip(b, b[1:]):
        assert s0 < e0 <= s1
    assert b[-1][1] <= chunks[-1].end + 0.1


def test_chunk_text_marks_a_speaker_turn_on_a_new_line():
    ws = _words("Is it true? Yes it is.")
    ws[3].speaker_change = True
    sents = split_sentences(ws)
    from hyt_worker.segment import Chunk
    assert chunk_text(Chunk(sents)) == "Is it true?\n— Yes it is."


FORMATS = [
    {"format_id": "135", "ext": "mp4", "vcodec": "avc1.4D401E", "acodec": "none", "height": 480, "tbr": 300},
    {"format_id": "136", "ext": "mp4", "vcodec": "avc1.64001F", "acodec": "none", "height": 720, "tbr": 500},
    {"format_id": "244", "ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 480, "tbr": 180},
    {"format_id": "140-drc", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 129, "language": "en",
     "format_note": "English original (default), medium, DRC"},
    {"format_id": "140-25", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 129, "language": "en",
     "format_note": "English original (default), medium"},
    {"format_id": "139-25", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 48, "language": "en",
     "format_note": "English original (default), low"},
    {"format_id": "140-3", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 129, "language": "fr",
     "format_note": "French, medium"},
    {"format_id": "140-20", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 129, "language": "zh-Hans",
     "format_note": "Chinese (Simplified), medium"},
]


def test_format_picking():
    assert _pick_video(FORMATS, 480)["format_id"] == "135"
    assert _pick_video(FORMATS, 720)["format_id"] == "136"
    assert _pick_audio(FORMATS, want_zh=False)["format_id"] == "140-25"  # original, not DRC, 128k
    assert _pick_audio(FORMATS, want_zh=True)["format_id"] == "140-20"
    assert _pick_audio([f for f in FORMATS if f.get("language") != "zh-Hans"], want_zh=True) is None


def test_batches_respect_the_character_limit():
    texts = ["x" * 1000] * 10
    groups = _batches(texts, limit=3500)
    assert [len(g) for g in groups] == [3, 3, 3, 1]
    assert sorted(i for g in groups for i in g) == list(range(10))


class _Broken:
    name = "broken"

    def translate_batch(self, texts):
        raise RuntimeError("down")


class _Upper:
    name = "upper"

    def translate_batch(self, texts):
        return [t.upper() for t in texts]


def test_fallback_translator_uses_the_next_backend():
    t = FallbackTranslator([_Broken(), _Upper()])
    assert t.translate_batch(["a", "b"]) == ["A", "B"]


def test_app_dir_is_the_folder_holding_the_venv_when_installed(tmp_path, monkeypatch):
    # On the NAS the package is installed into venv/site-packages, so __file__ cannot locate .env.
    from hyt_worker import main
    (tmp_path / "pyproject.toml").write_text("")
    monkeypatch.delenv("HYT_HOME", raising=False)
    monkeypatch.setattr(main.sys, "prefix", str(tmp_path / "venv"))
    assert main._app_dir() == tmp_path.resolve()
    monkeypatch.setenv("HYT_HOME", "/elsewhere")
    assert main._app_dir() == Path("/elsewhere")


def test_cached_translator_keeps_finished_batches_across_a_failure(tmp_path):
    from hyt_worker.translate import CachedTranslator

    class FailsSecondCall:
        name = "flaky"
        calls = 0

        def translate_batch(self, texts):
            FailsSecondCall.calls += 1
            if FailsSecondCall.calls == 2:
                raise RuntimeError("429")
            return [t.upper() for t in texts]

    path = tmp_path / "translations.json"
    texts = [f"t{i}" for i in range(60)]  # two steps of 40 + 20
    t = CachedTranslator(FailsSecondCall(), path)
    try:
        t.translate_batch(texts)
    except RuntimeError:
        pass
    assert len(json.loads(path.read_text())) == 40  # first step saved
    again = CachedTranslator(_Upper(), path)  # the retry only needs the missing 20
    assert again.translate_batch(texts) == [x.upper() for x in texts]


def test_translator_spec_parsing():
    from hyt_worker.translate import make_translator
    assert make_translator("google-gtx,translators:bing,translators").name == \
        "google-gtx+translators-bing+translators-google"
