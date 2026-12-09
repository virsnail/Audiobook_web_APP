"""Key words (2026-12-09): selection, meanings, the LLM budget guard and the request shape."""

import json
import os
from pathlib import Path

import httpx
import pytest

from hyt_worker import keywords as K
from hyt_worker import llm as L

NLTK_DIR = Path(os.environ.get("HYT_NLTK_DIR", Path(__file__).parent.parent / "nltk_data"))

# A podcast-style transcript written for these tests (segments as the worker would cut them).
TALK = [
    "— Welcome back to the show. Today my guest is Tina Morgan, who spent 26 years at Stanford "
    "studying resilience. Tina, it's an honor, and I admire your commitment.",
    "— Thanks, Steven. You know, um, resilience isn't a similar thing for everybody. Morgan Stanley hired "
    "me in 1999, and I saw vulnerable founders negotiating reluctantly with stubborn investors.",
    "And you can say,",
    "The relentless scrutiny was tedious, the momentum was fragile, yet skeptical entrepreneurs thrived on "
    "intuition, leverage and a profound craving for subtle hindsight.",
    "We couldn't figure it out, so we sat down and talked about it for a long time.",
]


@pytest.fixture(scope="module")
def vocab():
    if not (NLTK_DIR / "taggers").exists():
        pytest.skip("NLTK data not downloaded (set HYT_NLTK_DIR)")
    from hyt_worker.vocab import Vocab
    return Vocab(NLTK_DIR)


def _lemmas(ks):
    return [k.lemma for k in ks]


# ---- selection ----------------------------------------------------------------------------

def test_tiers_cross_frequency_band_with_cefr_level():
    t = K.tier_of
    assert t(4000, "B2") == 1 and t(9000, "C1") == 1  # the author's definition
    assert t(4000, None) == 1  # in no list: counts as hard
    assert t(4000, "A2") is None and t(9000, "A1") is None  # graded easy: never
    assert t(1500, "C1") is None and t(1999, None) is None  # the 2000 most common: never
    assert t(25000, "C1") is None  # rarely met again
    assert t(7000, "C2") == 2 and t(15000, "C1") == 2 and t(7000, "B1") == 2
    assert t(3500, "B1") == 3 and t(2500, "B2") == 3 and t(15000, "B1") == 3
    assert t(2500, "B1") == 4 and t(2500, None) == 4


def test_rank_counts_dictionary_words_not_inflected_forms_or_names(vocab):
    assert vocab.rank("the") == 1
    assert vocab.rank("fingers") is None and vocab.rank("finger") < 3000  # forms are folded into the lemma
    assert vocab.rank("london") is None and vocab.rank("steven") is None  # names are not vocabulary
    assert 3000 <= vocab.rank("entrepreneur") <= 10000 and vocab.rank("similar") < 2000
    assert vocab.cefr("honor", "noun") == "A2" and vocab.cefr("honor", "verb") == "B2"
    assert vocab.cefr("honour", "verb") == "B2" and vocab.cefr("resilience", "noun") == "C1"


def test_words_the_learner_knows_and_names_and_noise_are_never_picked(vocab):
    picked = K.select_keywords(TALK, vocab, reach=0)
    assert _lemmas(picked[0]) == ["resilience"]  # not honor, commitment, guest, show, spend, admire
    everything = {k.lemma for ks in picked for k in ks}
    assert not everything & {"honor", "commitment", "similar", "thing", "year", "tina", "morgan", "stanford",
                             "steven", "stanley", "um", "saw", "see", "isn", "couldn"}
    assert picked[2] == []  # a short segment with no hard word shows nothing
    # "exciting" may be tagged as a form of the rare verb "excite"; it is still an everyday word
    assert K.select_keywords(["This is exciting. I felt it was an interesting building."], vocab) == [[]]


def test_names_that_are_also_dictionary_words_are_told_apart_by_how_the_transcript_writes_them(vocab):
    texts = ["I flew to the Summit hotel with Amber. Amber is a hunter. She said the summit was amber at dawn, a real summit.",
             "Hunter is my friend. I told Hunter the truth, and Hunter laughed."]
    picked = K.select_keywords(texts, vocab, reach=0)
    assert [k.word for k in picked[0]] == ["summit", "amber", "dawn"]  # the lower-case uses only
    assert picked[1] == []  # "Hunter" opens a sentence, but mid-sentence it is always capitalised: a name


def test_inflections_become_lemmas_and_levels_come_from_the_lists_or_the_rank(vocab):
    by_lemma = {k.lemma: k for k in K.select_keywords(TALK, vocab, window=0, reach=0)[1]}
    assert by_lemma["negotiate"].word == "negotiating" and by_lemma["negotiate"].pos == "verb"
    assert by_lemma["investor"].word == "investors"
    assert by_lemma["reluctantly"].pos == "adv" and by_lemma["reluctantly"].cefr == "C1"
    v = by_lemma["vulnerable"]  # in no CEFR list: level estimated from the rank, and flagged
    assert v.est and v.cefr == "B2" and v.tier == 1 and 3000 <= v.rank <= 5000
    assert v.to_json() == {"pos": "adj", "word": "vulnerable", "lemma": "vulnerable", "zh": "", "cefr": "B2",
                           "rank": v.rank, "est": True}


def test_at_most_six_words_best_tier_first_shown_in_spoken_order(vocab):
    dense = K.select_keywords(TALK, vocab, window=0, reach=0)[3]
    assert len(dense) == 6 and all(k.tier == 1 for k in dense)
    assert [k.at for k in dense] == sorted(k.at for k in dense)
    # twelve candidates; the six kept are the most common of the target tier, so the rarer ones go
    assert max(k.rank for k in dense) < 7000 and "hindsight" not in _lemmas(dense)
    assert len(K.select_keywords(TALK, vocab, window=0, max_words=50, reach=0)[3]) >= 10


def test_a_word_is_not_repeated_within_the_window_but_comes_back_later(vocab):
    line = "That takes real resilience."
    filler = "And then we went home."
    texts = [line] + [filler] * 3 + [line] + [filler] * 3 + [line]
    picked = K.select_keywords(texts, vocab, window=5, reach=0)
    assert [_lemmas(p) for p in picked] == [["resilience"], [], [], [], [], [], [], [], ["resilience"]]
    assert _lemmas(K.select_keywords(TALK, vocab, reach=0)[1]).count("resilience") == 0  # shown one segment earlier


def test_phrasal_verbs_are_found_even_when_split_and_easy_ones_are_skipped(vocab):
    last = K.select_keywords(TALK, vocab, reach=0)[4]
    assert [(k.pos, k.word, k.lemma) for k in last] == [("phrase", "figure it out", "figure out")]
    assert last[0].to_json() == {"pos": "phrase", "word": "figure it out", "lemma": "figure out", "zh": ""}


def test_selection_is_deterministic(vocab):
    a, b = K.select_keywords(TALK, vocab, reach=0), K.select_keywords(TALK, vocab, reach=0)
    assert [[k.to_json() for k in ks] for ks in a] == [[k.to_json() for k in ks] for ks in b]


def _own(*rows):
    return [[K.Keyword("noun", w, w, 5000, "B2", at=n) for n, w in enumerate(row.split())] for row in rows]


def _show(rows):
    return [" ".join(k.lemma + ("*" if k.near else "") for k in row) for row in rows]


def test_free_places_are_filled_from_neighbours_nearest_first_earlier_before_later():
    own = _own("a1 a2", "b1", "c1 c2", "", "e1", "f1 f2", "g1", "h1")
    assert _show(K.fill_from_neighbours(own, reach=0 or 3)) == [
        "a1 a2 b1* c1* c2*",             # first segment: only later neighbours exist (segment 3 is empty)
        "b1 a1* a2* c1* c2* e1*",        # k-1, k+1, k-2 (none), k+2 (empty), k+3
        "c1 c2 b1* a1* a2* e1*",         # own first; k-1, k+1 (empty), k-2, k+2; full before f1
        "c1* c2* e1* b1* f1* f2*",       # no own word: k-1, k+1, k-2, k+2; a1 (k-3) no longer fits
        "e1 f1* f2* c1* c2* g1*",
        "f1 f2 e1* g1* h1* c1*",         # k+2 = h1 before k-3 = c1
        "g1 f1* f2* h1* e1*",
        "h1 g1* f1* f2* e1*",            # last segment: only earlier neighbours
    ]
    assert own[3] == [] and not any(k.near for row in own for k in row)  # the input is not changed


def test_borrowing_skips_lemmas_already_listed_and_never_exceeds_six():
    own = _own("x y", "x z y", "p q r s t u", "x w")
    rows = K.fill_from_neighbours(own)
    assert _show(rows)[0] == "x y z* p* q* r*"  # x and y of the neighbour are already there
    assert _show(rows)[2] == "p q r s t u"  # a full segment borrows nothing
    assert _show(rows)[1] == "x z y p* q* r*" and all(len(r) <= 6 for r in rows)
    assert _show(K.fill_from_neighbours(own, reach=1))[3] == "x w p* q* r* s*"
    borrowed = rows[0][2]
    assert (borrowed.home, borrowed.near) == (1, True)
    assert borrowed.to_json()["near"] is True and "near" not in rows[0][0].to_json() and "home" not in borrowed.to_json()


def test_select_keywords_borrows_by_default_and_own_words_keep_the_no_repeat_rule(vocab):
    own = K.select_keywords(TALK, vocab, reach=0)
    rows = K.select_keywords(TALK, vocab)
    assert [[k.lemma for k in r if not k.near] for r in rows] == [[k.lemma for k in r] for r in own]
    assert [k.lemma for k in rows[2]] == ["vulnerable", "founder", "negotiate", "reluctantly", "stubborn", "investor"]
    assert all(k.near and k.home == 1 for k in rows[2])  # "And you can say," shows the words just heard
    assert rows[0][0].lemma == "resilience" and len(rows[0]) == 6 and all(k.near for k in rows[0][1:])


def test_borrowed_words_cost_the_llm_nothing_and_carry_the_meaning_of_their_home_segment(tmp_path):
    texts = ["the pitch was high", "nothing here", "his sales pitch and a mentor"]
    own = [[_kw("pitch", at=4)], [], [_kw("pitch", at=10), _kw("mentor", at=22)]]
    plain, filled = (_FakeGlosser(answer=lambda key, word: "义:" + key) for _ in range(2))
    K.add_meanings(texts, own, _Dict(), _Senses(many={"pitch"}), plain, tmp_path / "a.json")
    rows = K.fill_from_neighbours(own)
    stats = K.add_meanings(texts, rows, _Dict(), _Senses(many={"pitch"}), filled, tmp_path / "b.json")
    assert filled.groups == plain.groups  # the very same request, word for word
    assert sum(len(w) for _, w in filled.groups[0]) == 3
    assert _show(rows) == ["pitch mentor*", "pitch* mentor*", "pitch mentor"]
    # the many-sense word keeps the meaning of the segment it was said in, also where it is borrowed
    assert rows[1][0].home == 0 and rows[1][0].zh == rows[0][0].zh == "义:pitch|noun@0"
    assert rows[2][0].zh == "义:pitch|noun@2" and rows[0][1].zh == rows[1][1].zh == "义:mentor|noun"
    assert stats == {"words": 6, "near": 3, "llm": 6, "mt": 0, "reused": 0}


# ---- meanings -----------------------------------------------------------------------------

class _Senses:
    """Stands in for Vocab where only the sense count matters."""

    def __init__(self, many=()):
        self.many = set(many)

    def senses(self, lemma, pos):
        return 9 if lemma in self.many else 1


class _Dict:
    name = "dict"

    def __init__(self):
        self.asked = []

    def translate_batch(self, texts):
        self.asked.append(list(texts))
        return ["译:" + t for t in texts]


class _FakeGlosser:
    def __init__(self, answer=lambda key, word: "义:" + key.split("|")[0], fail=False):
        self.answer, self.fail, self.groups = answer, fail, []

    def gloss(self, groups, on_batch=None, progress=None):
        self.groups.append(groups)
        if self.fail:
            raise RuntimeError("boom")
        got = {k: z for _, words in groups for k, w in words if (z := self.answer(k, w))}
        on_batch(got)
        return got

    def usage_summary(self):
        return {}


def _kw(lemma, pos="noun", at=0):
    return K.Keyword(pos, lemma, lemma, 5000, "B2", at=at)


def test_without_an_llm_every_meaning_comes_from_the_plain_translators(tmp_path):
    texts = ["a pitch here", "a pitch there"]
    kws = [[_kw("pitch", at=2)], [_kw("pitch", at=2), _kw("mentor", at=0)]]
    tr = _Dict()
    stats = K.add_meanings(texts, kws, tr, _Senses(), None, tmp_path / "keywords.json")
    assert tr.asked == [["mentor", "pitch"]]  # each lemma once
    assert [(k.zh, k.src) for ks in kws for k in ks] == [("译:pitch", "mt"), ("译:pitch", "mt"), ("译:mentor", "mt")]
    assert stats["mt"] == 3 and stats["llm"] == 0
    # a retry of the job reads its own file: no translator call at all
    again = _Dict()
    K.add_meanings(texts, [[_kw("pitch", at=2)], [_kw("mentor")]], again, _Senses(), None, tmp_path / "keywords.json")
    assert again.asked == []


def test_llm_meanings_first_then_translators_fill_what_it_left(tmp_path):
    texts = ["the pitch was high", "his sales pitch and a mentor", "a mentor again"]
    kws = [[_kw("pitch", at=4)], [_kw("pitch", at=10), _kw("mentor", at=22)], [_kw("mentor", at=2)]]
    g = _FakeGlosser(answer=lambda key, word: "" if key.endswith("@1") else "义:" + key)
    tr = _Dict()
    shared = K.MeaningCache(tmp_path / "kw_meanings.json")
    stats = K.add_meanings(texts, kws, tr, _Senses(many={"pitch"}), g, tmp_path / "keywords.json", shared)
    # "pitch" has many senses: asked in each segment; "mentor" has few: asked once for the whole video
    assert [[k for k, _ in words] for _, words in g.groups[0]] == [["pitch|noun@0"], ["pitch|noun@1", "mentor|noun"]]
    assert g.groups[0][0][0] == "the pitch was high"  # the context line
    assert (kws[0][0].zh, kws[0][0].src) == ("义:pitch|noun@0", "llm")
    assert (kws[1][0].zh, kws[1][0].src) == ("译:pitch", "mt")  # the LLM left it out: plain translator
    assert kws[1][1].zh == kws[2][0].zh == "义:mentor|noun" and stats == {"words": 4, "near": 0, "llm": 3, "mt": 1, "reused": 0}
    assert tr.asked == [["pitch"]]
    # the next video: the few-sense word comes from the shared file, the many-sense word is asked again
    g2 = _FakeGlosser()
    kws2 = [[_kw("mentor"), _kw("pitch", at=5)]]
    stats2 = K.add_meanings(["mentor pitch"], kws2, _Dict(), _Senses(many={"pitch"}), g2, tmp_path / "k2.json",
                            K.MeaningCache(tmp_path / "kw_meanings.json"))
    assert [k for _, words in g2.groups[0] for k, _ in words] == ["pitch|noun@0"] and stats2["reused"] == 1
    assert kws2[0][0].zh == "义:mentor|noun"


def test_an_llm_that_blows_up_never_fails_the_job(tmp_path):
    kws = [[_kw("mentor")]]
    K.add_meanings(["a mentor"], kws, _Dict(), _Senses(), _FakeGlosser(fail=True), tmp_path / "keywords.json")
    assert (kws[0][0].zh, kws[0][0].src) == ("译:mentor", "mt")


def test_context_sent_to_the_llm_is_the_neighbourhood_of_the_words():
    text = "one two three four five six seven eight nine ten " * 6 + "the pitch was high " + "and so on and on " * 12
    at = text.index("pitch")
    ctx = K.context_of(text, [K.Keyword("noun", "pitch", "pitch", at=at)])
    assert "the pitch was high" in ctx and len(ctx) < 170 and not ctx.startswith("one two three four five six seven eight nine ten one")
    assert K.context_of("a short pitch", [K.Keyword("noun", "pitch", "pitch", at=8)]) == "a short pitch"


# ---- LLM request shape --------------------------------------------------------------------

class _Clock:
    def __init__(self, t=1_800_000_000.0):  # 2027-01-15 08:00 UTC
        self.t, self.sleeps = t, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def _answer(content, tin=100, tout=20, headers=None, status=200):
    body = {"choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": tin, "completion_tokens": tout, "total_tokens": tin + tout}}
    return httpx.Response(status, json=body, headers=headers or {})


def _glosser(tmp_path, handler, models=("qwen/qwen3.8-27b",), limits=None, clock=None, usage="llm_usage.json"):
    clock = clock or _Clock()
    budget = L.Budget(tmp_path / "llm_budget.json", limits or L.Limits(), now=clock.now, sleep=clock.sleep)
    g = L.KeywordGlosser("https://llm.example/v1/", list(models), "SECRET-KEY", budget, usage_path=tmp_path / usage)
    g.client = httpx.Client(transport=httpx.MockTransport(handler), headers=g.client.headers)
    return g


GROUPS = [("We should negotiate carefully with stubborn investors.", [("negotiate|verb", "negotiate"), ("stubborn|adj", "stubborn")]),
          ("So let's figure it out.", [("figure out|phrase", "figure it out")])]


def test_request_is_small_json_mode_temperature_zero_and_reasoning_is_off(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return _answer('```json\n{"1":"谈判","2":"固执的","3":"弄清楚","4":"多余","x":"坏"}\n```')

    g = _glosser(tmp_path, handler)
    assert g.gloss(GROUPS) == {"negotiate|verb": "谈判", "stubborn|adj": "固执的", "figure out|phrase": "弄清楚"}
    assert len(seen) == 1  # three words, two segments: one request
    req, body = seen[0], json.loads(seen[0].content)
    assert str(req.url) == "https://llm.example/v1/chat/completions" and req.headers["authorization"] == "Bearer SECRET-KEY"
    assert body["model"] == "qwen/qwen3.8-27b" and body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"} and body["reasoning_effort"] == "none"
    assert "include_reasoning" not in body and body["max_completion_tokens"] == 98  # ceil(3 words * 9 * 1.4) + 60
    assert [m["role"] for m in body["messages"]] == ["system", "user"] and "JSON" in body["messages"][0]["content"]
    assert body["messages"][1]["content"] == ("We should negotiate carefully with stubborn investors.\n1 negotiate\n2 stubborn\n"
                                              "So let's figure it out.\n3 figure it out")
    assert L.estimate_tokens(L.SYSTEM) < 130  # the fixed cost of every request stays small


def test_gpt_oss_gets_low_reasoning_hidden_and_room_to_think(tmp_path):
    seen = []
    g = _glosser(tmp_path, lambda r: (seen.append(json.loads(r.content)), _answer('{"1":"谈判","2":"固执的","3":"弄清楚"}'))[1],
                 models=("openai/gpt-oss-120b",))
    assert len(g.gloss(GROUPS)) == 3
    assert seen[0]["reasoning_effort"] == "low" and seen[0]["include_reasoning"] is False
    assert seen[0]["max_completion_tokens"] == 98 + L.REASONING_ALLOWANCE
    assert L.reasoning_params("llama-3.3-70b-versatile") == {} and L.reasoning_params("qwen/qwen3.8-27b", "off") == {}


def test_unusable_meanings_are_dropped_not_shown(tmp_path):
    g = _glosser(tmp_path, lambda r: _answer('{"1":"negotiate","2":"固执的；顽固的；不听劝的；难以说服的人","3":42}'))
    assert g.gloss(GROUPS) == {"stubborn|adj": "固执的"}  # English answer and a number dropped, a list cut short


def test_an_endpoint_that_rejects_the_reasoning_switch_is_asked_again_without_it(tmp_path):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(400, json={"error": "unknown parameter"}) if len(seen) == 1 else _answer('{"1":"谈判"}')

    assert _glosser(tmp_path, handler).gloss(GROUPS) == {"negotiate|verb": "谈判"}
    assert "reasoning_effort" in seen[0] and "reasoning_effort" not in seen[1]


def test_many_words_are_packed_into_few_requests(tmp_path):
    groups = [(f"Context sentence number {i} with a few more words in it to look real.", [(f"w{i}|noun", f"word{i}")])
              for i in range(400)]
    sizes = []

    def handler(request):
        user = json.loads(request.content)["messages"][1]["content"]
        n = sum(1 for line in user.split("\n") if line.split(" ")[0].isdigit())
        sizes.append(n)
        return _answer(json.dumps({str(i): "含义" for i in range(1, n + 1)}), tin=2000, tout=600)

    clock = _Clock()
    g = _glosser(tmp_path, handler, clock=clock)
    assert len(g.gloss(groups)) == 400
    assert len(sizes) <= 6 and max(sizes) <= L.BATCH_WORDS
    # 2600 tokens a request against 8000 a minute: the pacer had to wait, and never let a minute overflow
    assert clock.sleeps and sum(clock.sleeps) >= 60


# ---- budget guard -------------------------------------------------------------------------

def test_usage_is_counted_from_the_answer_and_kept_on_disk_never_the_key(tmp_path):
    g = _glosser(tmp_path, lambda r: _answer('{"1":"谈判","2":"固执的","3":"弄清楚"}', tin=140, tout=31,
                                             headers={"x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "990",
                                                      "x-ratelimit-remaining-tokens": "7800", "x-ratelimit-reset-tokens": "1.5s"}))
    g.gloss(GROUPS)
    state = json.loads((tmp_path / "llm_budget.json").read_text())
    # tokens from `usage`; the provider had already counted 10 requests today, so its number wins
    assert state == {"day": "2027-01-15", "models": {"qwen/qwen3.8-27b": {"req": 10, "tok": 171, "blocked_until": 0}}}
    assert json.loads((tmp_path / "llm_usage.json").read_text())["qwen/qwen3.8-27b"] == {"req": 1, "tok": 171, "in": 140, "out": 31}
    summary = g.usage_summary()
    assert summary["asked"] == 3 and summary["answered"] == 3
    assert summary["models"]["qwen/qwen3.8-27b"]["day_tokens_left"] == 180_000 - 171
    assert "SECRET-KEY" not in (tmp_path / "llm_budget.json").read_text() + json.dumps(summary)


def test_exhausted_day_budget_sends_nothing_and_leaves_the_words_to_the_fallback(tmp_path):
    (tmp_path / "llm_budget.json").write_text(json.dumps(
        {"day": "2027-01-15", "models": {"qwen/qwen3.8-27b": {"req": 40, "tok": 179_990, "blocked_until": 0}}}))
    calls = []
    g = _glosser(tmp_path, lambda r: calls.append(1) or _answer("{}"))
    assert g.gloss(GROUPS) == {} and calls == []
    # ... and through the whole stage the words still get meanings
    kws = [[_kw("mentor")]]
    K.add_meanings(["a mentor"], kws, _Dict(), _Senses(), g, tmp_path / "keywords.json")
    assert (kws[0][0].zh, kws[0][0].src) == ("译:mentor", "mt") and calls == []


def test_a_new_utc_day_starts_from_zero(tmp_path):
    (tmp_path / "llm_budget.json").write_text(json.dumps(
        {"day": "2027-01-14", "models": {"qwen/qwen3.8-27b": {"req": 900, "tok": 199_000, "blocked_until": 0}}}))
    calls = []
    g = _glosser(tmp_path, lambda r: calls.append(1) or _answer('{"1":"谈判"}'))
    assert g.gloss(GROUPS) == {"negotiate|verb": "谈判"} and len(calls) == 1
    assert json.loads((tmp_path / "llm_budget.json").read_text())["day"] == "2027-01-15"
    # the day also rolls over inside a long-running job
    clock = _Clock()
    b = L.Budget(None, now=clock.now, sleep=clock.sleep)
    b.spent("m", 5000)
    clock.t += 86400
    assert b.used("m") == {"req": 0, "tok": 0, "blocked_until": 0}


def test_one_job_may_use_only_its_share_so_two_jobs_fit_in_a_day(tmp_path):
    lim = L.Limits()
    assert lim.tpd * lim.job_share == 90_000 and lim.rpd * lim.job_share == 450
    assert 2 * lim.tpd * lim.job_share <= lim.tpd * (1 - lim.reserve)  # two full shares fit under the reserve
    groups = [(f"Context sentence number {i} with a few more words in it to look real.", [(f"w{i}|noun", f"word{i}")])
              for i in range(600)]
    calls = []

    def handler(request):
        calls.append(1)
        return _answer(json.dumps({str(i): "含义" for i in range(1, 151)}), tin=30_000, tout=10_000)  # absurdly costly

    g = _glosser(tmp_path, handler)
    got = g.gloss(groups)
    assert len(calls) == 3 and 0 < len(got) < 600  # 120,000 tokens used: over the share, the job stops asking
    # a retry of the same job remembers what the job already used ...
    assert _glosser(tmp_path, handler).gloss(groups) == {} and len(calls) == 3
    # ... while another job the same day still has its own share (day: 120,000 of 180,000 used)
    other = _glosser(tmp_path, handler, usage="other_job.json")
    assert other.gloss(groups) and len(calls) == 5 and other.gloss(groups) == {}  # then the day budget is the limit


def test_429_with_a_long_wait_falls_back_and_is_remembered_for_later_jobs(tmp_path):
    calls = []
    clock = _Clock()

    def handler(request):
        calls.append(1)
        return httpx.Response(429, json={"error": "rate limit"}, headers={"retry-after": "3600"})

    assert _glosser(tmp_path, handler, clock=clock).gloss(GROUPS) == {}
    assert len(calls) == 1 and clock.sleeps == []  # no retry storm, no long sleep
    assert _glosser(tmp_path, handler, clock=clock).gloss(GROUPS) == {} and len(calls) == 1  # the next job does not ask
    clock.t += 3601
    assert _glosser(tmp_path, lambda r: _answer('{"1":"谈判"}'), clock=clock).gloss(GROUPS) == {"negotiate|verb": "谈判"}


def test_429_with_a_short_wait_is_waited_out_once_or_twice(tmp_path):
    calls = []
    clock = _Clock()

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={}, headers={"retry-after": "7"})
        return _answer('{"1":"谈判","2":"固执的","3":"弄清楚"}')

    assert len(_glosser(tmp_path, handler, clock=clock).gloss(GROUPS)) == 3
    assert len(calls) == 2 and clock.sleeps == [7.5]


def test_the_second_model_takes_over_when_the_first_has_no_budget(tmp_path):
    (tmp_path / "llm_budget.json").write_text(json.dumps(
        {"day": "2027-01-15", "models": {"qwen/qwen3.8-27b": {"req": 0, "tok": 180_000, "blocked_until": 0}}}))
    used = []
    g = _glosser(tmp_path, lambda r: used.append(json.loads(r.content)["model"]) or _answer('{"1":"谈判"}'),
                 models=("qwen/qwen3.8-27b", "openai/gpt-oss-120b"))
    assert g.gloss(GROUPS) == {"negotiate|verb": "谈判"} and used == ["openai/gpt-oss-120b"]


def test_server_errors_and_broken_answers_end_quietly(tmp_path):
    calls = []
    g = _glosser(tmp_path, lambda r: calls.append(1) or httpx.Response(500))
    assert g.gloss(GROUPS) == {} and len(calls) == 2  # one retry, then give up
    g = _glosser(tmp_path, lambda r: _answer("sorry, I cannot"), usage="b.json")
    assert g.gloss(GROUPS) == {}

    def down(request):
        raise httpx.ConnectError("no route")

    assert _glosser(tmp_path, down, usage="c.json").gloss(GROUPS) == {}


def test_pacer_keeps_tokens_and_requests_under_the_minute_limits():
    clock = _Clock()
    b = L.Budget(None, L.Limits(), now=clock.now, sleep=clock.sleep)
    assert b.wait_turn("m", 3000) == 0
    b.spent("m", 3000)
    assert b.wait_turn("m", 3000) == 0
    b.spent("m", 3000)
    assert b.wait_turn("m", 3000) == 60.5  # 9000 > 90 % of 8000: wait until the first request is a minute old
    for _ in range(27):
        b.spent("m", 1)
    assert b.wait_turn("m", 1) > 0  # 28th request of the minute: over 90 % of 30
    # the provider's own header says the minute is nearly used up: believe it
    b2 = L.Budget(None, L.Limits(), now=clock.now, sleep=clock.sleep)
    b2.spent("m", 100, {"x-ratelimit-remaining-tokens": "50", "x-ratelimit-reset-tokens": "12s"})
    assert b2.wait_turn("m", 2000) == 12.5
    assert L.parse_duration("2m59.56s") == pytest.approx(179.56) and L.parse_duration("120ms") == pytest.approx(0.12)


def test_no_key_means_no_llm(tmp_path, monkeypatch):
    monkeypatch.setenv("HYT_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("HYT_LLM_MODEL", "qwen/qwen3.8-27b, openai/gpt-oss-120b")
    monkeypatch.delenv("HYT_LLM_API_KEY", raising=False)
    assert L.glosser_from_env(tmp_path, tmp_path) is None
    monkeypatch.setenv("HYT_LLM_API_KEY", "k")
    g = L.glosser_from_env(tmp_path, tmp_path)
    assert g.models == ["qwen/qwen3.8-27b", "openai/gpt-oss-120b"] and g.budget.limits.tpd == 200_000


# ---- pipeline -----------------------------------------------------------------------------

def test_build_package_translates_segments_without_the_llm_and_keys_words_with_it(tmp_path, monkeypatch, vocab):
    from test_worker import _Upper, _m4a

    from hyt_worker import pipeline
    from hyt_worker.download import Downloaded

    work = tmp_path / "w"
    work.mkdir()
    sentences = ["We should negotiate carefully with stubborn investors today.",
                 "Then the fragile market collapsed overnight.",
                 "Ambitious founders rarely sleep well at night."]
    events = [{"tStartMs": i * 30000, "dDurationMs": 4000, "segs": [{"utf8": s}]} for i, s in enumerate(sentences)]
    (work / "en.json3").write_text(json.dumps({"events": events}))
    _m4a(work / "en.m4a", 95.0)
    monkeypatch.setattr(pipeline, "download_all", lambda *a, **k: Downloaded(
        "vid", "T", "C", 95.0, has_zh_audio=True, en_caption_kind="manual", has_zh_captions=False))
    glosser = _FakeGlosser(answer=lambda key, word: "语境义" if key.startswith(("stubborn", "fragile")) else "")
    pkg = pipeline.build_package("u", work, _Upper(), NLTK_DIR, glosser=glosser,
                                 meanings=K.MeaningCache(tmp_path / "state" / "kw_meanings.json"))
    segs = json.loads((work / "segments.json").read_text())["segments"]
    assert [s["zh"] for s in segs] == [s.upper() for s in sentences]  # the plain translator, never the LLM
    assert pkg["translator"] == "upper"
    words = {k["lemma"]: k for s in segs for k in s["kw"]}
    assert words["stubborn"]["zh"] == "语境义" and words["stubborn"]["src"] == "llm"
    assert words["negotiate"]["zh"] == "NEGOTIATE" and words["negotiate"]["src"] == "mt"
    assert all(set(k) <= {"pos", "word", "lemma", "zh", "cefr", "rank", "est", "src", "near"} and k["zh"] for s in segs for k in s["kw"])
    assert all(k["pos"] in {"verb", "noun", "adj", "adv", "phrase"} for s in segs for k in s["kw"])
    assert pkg["checks"]["keywords"]["llm"] >= 2 and (tmp_path / "state" / "kw_meanings.json").exists()


def test_rekey_rewrites_only_the_key_words_of_an_existing_package(tmp_path, monkeypatch, vocab):
    from hyt_worker import main

    old = {"schema": 1, "video_id": "vid", "source_url": "u", "title": "标题", "duration": 12.5, "translator": "google-dict+google-gtx",
           "checks": {"en_audio_s": 12.5, "zh_audio": "edge-tts (none)"}, "files": {"video": "video.mp4", "thumb": None},
           "segments": [
               {"i": 0, "start": 0.0, "end": 5.0, "en": "Learning how to bounce back from failures takes resilience.", "zh": "旧译文",
                "zh_yt": "油管字幕", "kw": [{"pos": "verb", "word": "takes", "lemma": "take", "zh": "拿"}], "tts": [0.0, 2.1]},
               {"i": 1, "start": 5.0, "end": 9.25, "en": "And you can say,", "zh": "你可以说", "kw": [], "tts": [2.1, 3.0]}]}
    src = tmp_path / "segments.json"
    src.write_text(json.dumps(old, ensure_ascii=False))
    for name, value in (("HYT_WORK_DIR", tmp_path / "work"), ("HYT_STATE_DIR", tmp_path / "state"), ("HYT_NLTK_DIR", NLTK_DIR)):
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv("HYT_LLM_API_KEY", raising=False)
    monkeypatch.setattr(main, "_translator", lambda cfg, work: _Dict())
    assert main.cmd_rekey(str(src), None) == 0
    assert json.loads(src.read_text()) == old  # the source file is not touched
    new = json.loads((tmp_path / "segments.rekeyed.json").read_text())
    seg = new["segments"][0]
    assert [k["lemma"] for k in seg["kw"]] == ["bounce back", "resilience"]  # not also "bounce"
    assert seg["kw"][0] == {"pos": "phrase", "word": "bounce back", "lemma": "bounce back", "zh": "译:bounce back", "src": "mt"}
    assert [k["lemma"] for k in new["segments"][1]["kw"]] == ["bounce back", "resilience"] and all(k["near"] for k in new["segments"][1]["kw"])
    assert new["checks"].pop("keywords") == {"words": 4, "near": 2, "llm": 0, "mt": 4, "reused": 0}
    # everything else is exactly as it was: package fields, their order, every other segment field
    assert list(new) == list(old) and [list(s) for s in new["segments"]] == [list(s) for s in old["segments"]]
    for a, b in zip(new["segments"], old["segments"]):
        a["kw"] = b["kw"]
    assert new == old
