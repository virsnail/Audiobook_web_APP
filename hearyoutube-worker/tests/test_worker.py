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


def test_http_429_stops_at_once_and_marks_the_chain_rate_limited():
    import httpx
    import pytest
    from hyt_worker.translate import FallbackTranslator, GoogleGtxTranslator, RateLimited

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    g = GoogleGtxTranslator(pause=0)
    g.client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(RateLimited):
        FallbackTranslator([g, _Broken()]).translate_batch(["hello"])
    assert len(calls) == 1  # no hammering after a 429


def _fake_llm(tmp_path, handler):
    import httpx
    from hyt_worker.llm import LlmLesson
    llm = LlmLesson("https://llm.example/v1", "m", "k", tmp_path / "lesson.json", batch=2, pause=0)
    llm.client = httpx.Client(transport=httpx.MockTransport(handler))
    return llm


def test_llm_lesson_parses_batches_caches_and_leaves_failures_to_the_fallback(tmp_path):
    import httpx
    calls = []

    def handler(request):
        items = json.loads(json.loads(request.content)["messages"][1]["content"])["items"]
        calls.append(len(items))
        if len(calls) == 2:
            return httpx.Response(500)
        out = {"items": [{"id": x["id"], "zh": "中" + x["en"], "kw": {w: "义" for w in x["kw"]}} for x in items]}
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(out) + "\n```"}}]})

    texts = ["a", "b", "c", "d"]
    got = _fake_llm(tmp_path, handler).run(texts, [["Run"], [], [], []])
    assert got[0] == {"zh": "中a", "kw": {"run": "义"}} and got[1]["zh"] == "中b"
    assert got[2] is None and got[3] is None  # second batch failed: left to the plain translators
    # A retry only asks for what is missing.
    again = _fake_llm(tmp_path, lambda r: handler(r) if False else httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"items": [{"id": 2, "zh": "中c", "kw": {}}, {"id": 3, "zh": "中d", "kw": {}}]})}}]}))
    assert [x["zh"] for x in again.run(texts, [[], [], [], []])] == ["中a", "中b", "中c", "中d"]


def test_build_package_mixes_llm_results_with_the_plain_fallback(tmp_path, monkeypatch):
    import os
    import pytest
    from hyt_worker import pipeline
    from hyt_worker.download import Downloaded

    nltk_dir = Path(os.environ.get("HYT_NLTK_DIR", Path(__file__).parent.parent / "nltk_data"))
    if not (nltk_dir / "taggers").exists():
        pytest.skip("NLTK data not downloaded (set HYT_NLTK_DIR)")
    work = tmp_path / "w"
    work.mkdir()
    sentences = ["We should negotiate carefully with stubborn investors today.",
                 "Then the fragile market collapsed overnight.",
                 "Ambitious founders rarely sleep well at night."]
    events = [{"tStartMs": i * 30000, "dDurationMs": 4000, "segs": [{"utf8": s}]} for i, s in enumerate(sentences)]
    (work / "en.json3").write_text(json.dumps({"events": events}))
    monkeypatch.setattr(pipeline, "download_all", lambda *a, **k: Downloaded(
        "vid", "T", "C", 95.0, has_zh_audio=True, en_caption_kind="manual", has_zh_captions=False))

    class FakeLlm:
        name = "llm:fake"

        def run(self, en, kw):  # finishes only the first chunk, with an in-context meaning
            return [{"zh": "LLM译文", "kw": {w.lower(): "语境义" for w in kw[0]}}] + [None] * (len(en) - 1)

    pkg = pipeline.build_package("u", work, _Upper(), nltk_dir, llm=FakeLlm())
    segs = json.loads((work / "segments.json").read_text())["segments"] if (work / "segments.json").exists() else pkg["segments"]
    assert segs[0]["zh"] == "LLM译文" and all(k["zh"] == "语境义" for k in segs[0]["kw"])
    assert segs[1]["zh"] == sentences[1].upper()  # fallback translated the rest
    assert all(k["zh"] for s in segs[1:] for k in s["kw"])  # fallback keyword meanings filled


def _dict_translator(handler):
    import httpx
    from hyt_worker.translate import GoogleDictTranslator
    t = GoogleDictTranslator(pause=0)
    t.client = httpx.Client(transport=httpx.MockTransport(handler))
    return t


def test_google_dict_batches_with_repeated_q_fields_one_answer_each():
    import httpx
    from urllib.parse import parse_qsl
    seen = []

    def handler(request):
        qs = [v for k, v in parse_qsl(request.content.decode()) if k == "q"]
        seen.append(len(qs))
        assert request.url.params["client"] == "dict-chrome-ex"
        return httpx.Response(200, json=["译" + q for q in qs])

    texts = [f"line {i}\n— reply" for i in range(5)]
    assert _dict_translator(handler).translate_batch(texts) == ["译" + t for t in texts]
    assert seen == [5]  # one request for the whole small batch


def test_a_google_429_skips_the_other_google_endpoint_but_not_other_providers(monkeypatch):
    import httpx
    import pytest
    from hyt_worker.translate import FallbackTranslator, GoogleGtxTranslator, RateLimited

    gtx_calls = []
    gtx = GoogleGtxTranslator(pause=0)
    gtx.client = httpx.Client(transport=httpx.MockTransport(lambda r: gtx_calls.append(r) or httpx.Response(200, json=[[["x"]]])))
    dict429 = _dict_translator(lambda r: httpx.Response(429))
    with pytest.raises(RateLimited):
        FallbackTranslator([dict429, gtx]).translate_batch(["hello"])
    assert gtx_calls == []  # a 429 is respected, not routed around
    other = _Upper()  # a different provider may still be asked
    assert FallbackTranslator([dict429, gtx, other]).translate_batch(["a"]) == ["A"]


def test_a_broken_dict_endpoint_falls_back_to_gtx(monkeypatch):
    import httpx
    from hyt_worker import translate
    from hyt_worker.translate import FallbackTranslator, GoogleGtxTranslator
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    broken = _dict_translator(lambda r: httpx.Response(200, json={"changed": "format"}))
    gtx = GoogleGtxTranslator(pause=0)
    gtx.client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[[["你好", "hello"]]])))
    assert FallbackTranslator([broken, gtx]).translate_batch(["hello"]) == ["你好"]


# --- 2026-12-09: Google answered one batch with "" for every line (HTTP 200, right length). ---

def test_google_dict_retries_a_batch_answered_with_empty_strings(monkeypatch):
    import httpx
    from urllib.parse import parse_qsl
    from hyt_worker import translate
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    calls = []

    def handler(request):
        qs = [v for k, v in parse_qsl(request.content.decode()) if k == "q"]
        calls.append(1)
        return httpx.Response(200, json=["" for _ in qs] if len(calls) == 1 else ["译" + q for q in qs])

    assert _dict_translator(handler).translate_batch(["a", "b"]) == ["译a", "译b"]
    assert len(calls) == 2


def test_google_dict_that_keeps_answering_empty_fails_so_the_chain_moves_on(monkeypatch):
    import httpx
    from hyt_worker import translate
    from hyt_worker.translate import FallbackTranslator
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    empty = _dict_translator(lambda r: httpx.Response(200, json=[""]))
    assert FallbackTranslator([empty, _Upper()]).translate_batch(["a"]) == ["A"]


def test_fallback_does_not_accept_empty_answers_from_any_backend():
    from hyt_worker.translate import FallbackTranslator

    class Blank:
        name = provider = "blank"

        def translate_batch(self, texts):
            return ["" for _ in texts]

    assert FallbackTranslator([Blank(), _Upper()]).translate_batch(["a", ""]) == ["A", ""]


def test_cached_translator_never_stores_an_empty_translation(tmp_path):
    from hyt_worker.translate import CachedTranslator
    answers = iter([["", "B"], ["A"]])

    class Flaky:
        name = "flaky"

        def translate_batch(self, texts):
            return next(answers)

    c = CachedTranslator(Flaky(), tmp_path / "t.json")
    assert c.translate_batch(["a", "b"]) == ["", "B"]
    assert c.translate_batch(["a", "b"]) == ["A", "B"]  # only "a" is asked again


def test_build_package_refuses_to_finish_with_untranslated_chunks(tmp_path, monkeypatch):
    import os
    import pytest
    from hyt_worker import pipeline
    from hyt_worker.download import Downloaded

    nltk_dir = Path(os.environ.get("HYT_NLTK_DIR", Path(__file__).parent.parent / "nltk_data"))
    if not (nltk_dir / "taggers").exists():
        pytest.skip("NLTK data not downloaded (set HYT_NLTK_DIR)")
    work = tmp_path / "w"
    work.mkdir()
    events = [{"tStartMs": i * 30000, "dDurationMs": 4000, "segs": [{"utf8": s}]}
              for i, s in enumerate(["Hello there my friend.", "Markets collapsed overnight."])]
    (work / "en.json3").write_text(json.dumps({"events": events}))
    monkeypatch.setattr(pipeline, "download_all", lambda *a, **k: Downloaded(
        "vid", "T", "C", 65.0, has_zh_audio=True, en_caption_kind="manual", has_zh_captions=False))

    class HalfBlank:  # chunk text gets "", keyword lemmas get a meaning
        name = "half"

        def translate_batch(self, texts):
            return ["" if " " in t else t.upper() for t in texts]

    with pytest.raises(RuntimeError, match="untranslated"):
        pipeline.build_package("u", work, HalfBlank(), nltk_dir)
