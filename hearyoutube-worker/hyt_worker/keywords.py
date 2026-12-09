"""Up to six key words per segment: common enough to be worth learning, yet hard.

`select_keywords(texts, vocab)` is a pure function over the segments' English texts: no network,
no clock, the same input always gives the same words. `add_meanings` then fills in the Chinese
meanings (LLM in context when the budget allows, else the plain translator chain); `keyword_stage`
runs both and is what the pipeline and the `rekey` command call.

Pure Python (NLTK perceptron tagger + WordNet) because the NAS has glibc 2.23 and cannot load
modern binary NLP wheels. The selection rules and their reasons are in doc/architecture.md.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import nltk

from .vocab import LEVELS, Vocab

log = logging.getLogger(__name__)

NLTK_PACKAGES = ["averaged_perceptron_tagger_eng", "wordnet", "omw-1.4", "stopwords"]

MAX_WORDS = 6  # shown per segment
BAND_LOW, BAND_HIGH = 3000, 10000  # mid-frequency band: the target
NEAR_LOW = 2000  # below this rank the learner knows the word, whatever a list says
FAR_HIGH = 20000  # beyond this rank a word is rarely met again
EST_B2_MAX = 5000  # a word in no CEFR list: estimated B2 up to this rank, C1 up to BAND_HIGH, C2 after
RECENT_WINDOW = 20  # a word shown in one of the last N segments is not shown again (about 5 minutes)
MAX_PHRASES = 2  # phrasal verbs per segment
NEAR_REACH = 3  # free places are filled with the own words of segments up to this far away
AMBIG_MAX = 2  # a word with more WordNet senses than this is asked about in every segment it is shown

_TAG_POS = (("VB", "verb"), ("NN", "noun"), ("JJ", "adj"), ("RB", "adv"))
_WN = {"verb": "v", "noun": "n", "adj": "a", "adv": "r"}
_TOKEN_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*|[.?!]+|—|>>|[,;:]")
_SENTENCE_END = re.compile(r"[.?!]+|—|>>")
_FILLERS = {
    "gonna", "wanna", "gotta", "kinda", "sorta", "yeah", "yep", "nope", "okay", "ok", "um", "uh",
    "hmm", "huh", "wow", "gosh", "hey", "oh", "ah", "blah", "lol",
}
_PARTICLES = {"up", "out", "off", "down", "away", "back", "over", "in", "on", "through", "around", "along",
              "apart", "forward", "across", "aside"}
_ADVERB_PARTICLES = {"up", "out", "off", "down", "away", "back", "over"}  # accepted when tagged RB too
# Phrasal verbs an upper-intermediate learner already knows (a judgement list; edit freely).
_EASY_PHRASES = {
    "go on", "go out", "go back", "go away", "go up", "go down", "go in", "go through", "go over", "go off",
    "come on", "come in", "come back", "come out", "come up", "come down", "come over", "come along",
    "get up", "get out", "get back", "get in", "get on", "get off", "get down", "get away", "get through",
    "wake up", "sit down", "stand up", "sit up", "lie down", "grow up", "find out", "pick up", "give up",
    "turn on", "turn off", "turn up", "turn down", "turn around", "put on", "put down", "put away",
    "take off", "take out", "take away", "take back", "look up", "look out", "look back", "look around",
    "hang on", "hold on", "shut up", "hurry up", "slow down", "calm down", "write down", "move on",
    "carry on", "set up", "end up", "show up", "work out", "fill in", "fill out", "log in", "sign up",
    "check in", "check out", "walk away", "run away", "throw away", "give back", "bring back", "call back",
    "pay back", "stay up", "clean up", "speak up", "open up", "start out", "start off", "start up",
    "be on", "be in", "be out", "be up", "be off", "be over", "be back", "be down", "be about", "be through",
    "have on", "do in", "do up", "make out", "see through", "come up to", "go up to", "walk up to",
}
# Everyday words younger than the CEFR lists (so not graded there) that every learner knows.
_MODERN_BASICS = {"podcast", "email", "online", "internet", "website", "blog", "app", "video", "smartphone",
                  "laptop", "tweet", "selfie", "emoji", "download", "upload", "login", "startup", "wifi"}


def ensure_nltk_data(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    if str(data_dir) not in nltk.data.path:
        nltk.data.path.insert(0, str(data_dir))
    for pkg in NLTK_PACKAGES:
        try:
            nltk.data.find(_resource_path(pkg))
        except LookupError:
            nltk.download(pkg, download_dir=str(data_dir), quiet=True)


def _resource_path(pkg: str) -> str:
    if pkg.startswith("averaged"):
        return f"taggers/{pkg}"
    return f"corpora/{pkg}"


@dataclass(slots=True)
class Keyword:
    pos: str  # verb | noun | adj | adv | phrase
    word: str  # as spoken
    lemma: str  # dictionary form, translated and shown
    rank: int | None = None  # frequency rank of the lemma (1 = most common); None for a phrase
    cefr: str | None = None  # B1 | B2 | C1 | C2; None for a phrase
    est: bool = False  # True: the word is in no CEFR list, the level is estimated from the rank
    tier: int = 1  # 1 = the target band, 2 and 3 = fill (not written to the package)
    at: int = 0  # character offset in the segment text
    zh: str = ""
    src: str = ""  # llm | mt: where the meaning came from
    near: bool = False  # True: borrowed from a neighbouring segment (`home`), not said in this one
    home: int = -1  # index of the segment the word is said in (set for borrowed words)

    @property
    def key(self) -> str:
        return f"{self.lemma}|{self.pos}"

    def to_json(self) -> dict:
        out: dict = {"pos": self.pos, "word": self.word, "lemma": self.lemma, "zh": self.zh}
        if self.cefr:
            out["cefr"] = self.cefr
        if self.rank:
            out["rank"] = self.rank
        if self.est:
            out["est"] = True
        if self.src:
            out["src"] = self.src
        if self.near:
            out["near"] = True
        return out


def tier_of(rank: int, cefr: str | None) -> int | None:
    """1 = frequency band 3000-10000 crossed with level B2-C1 (the author's definition; a word in
    no list counts as hard). 2, 3, 4 = neighbours used to fill a segment, nearest first.
    None = never shown: the 2000 most common words, anything graded A1-A2, anything beyond 20000."""
    if rank < NEAR_LOW or rank > FAR_HIGH or cefr in ("A1", "A2"):
        return None
    if rank < BAND_LOW:  # the edge of the "known" zone: graded hard first, the rest last
        return 3 if cefr in ("B2", "C1", "C2") else 4
    if rank <= BAND_HIGH:
        if cefr in ("B2", "C1", None):
            return 1
        if cefr == "C2":
            return 2
        return 2 if rank >= EST_B2_MAX else 3  # B1: the rarer half first
    return 3 if cefr == "B1" else 2


def estimated_level(rank: int) -> str:
    return "B1" if rank < BAND_LOW else "B2" if rank <= EST_B2_MAX else "C1" if rank <= BAND_HIGH else "C2"


@dataclass(slots=True)
class _Tok:
    text: str  # what the tagger sees
    raw: str  # as written
    at: int
    word: bool
    skip: bool = False  # name, acronym, contraction


def _tokenize(text: str) -> list[_Tok]:
    """Words and punctuation; `text` of a sentence-initial word is still as written here."""
    toks: list[_Tok] = []
    for m in _TOKEN_RE.finditer(text):
        raw = m.group(0)
        if not raw[0].isalpha():
            toks.append(_Tok(raw, raw, m.start(), False))
            continue
        if raw.lower().endswith(("'s", "’s")) and len(raw) > 2:  # possessive: tag noun and 's apart
            toks.append(_Tok(raw[:-2], raw[:-2], m.start(), True))
            toks.append(_Tok("'s", raw[-2:], m.end() - 2, False))
        else:
            toks.append(_Tok(raw, raw, m.start(), True, skip="'" in raw or "’" in raw))
    return toks


def _sentence_initial(toks: list[_Tok]) -> list[bool]:
    out, start = [], True
    for t in toks:
        out.append(start and t.word)
        if t.word:
            start = False
        elif _SENTENCE_END.fullmatch(t.raw):
            start = True
    return out


def _mark_names(all_toks: list[list[_Tok]]) -> None:
    """Names are found from the whole transcript: a word written with a capital in the middle of
    a sentence is a name; at the start of a sentence it is one when it is capitalised mid-sentence
    elsewhere at least as often as it is written in lower case. Everything else at the start of a
    sentence is lower-cased for the tagger."""
    lower: Counter[str] = Counter()
    midcap: Counter[str] = Counter()
    firsts = [_sentence_initial(toks) for toks in all_toks]
    for toks, first in zip(all_toks, firsts):
        for t, f in zip(toks, first):
            if not t.word:
                continue
            if t.raw[0].islower():
                lower[t.raw.lower()] += 1
            elif not f:
                midcap[t.raw.lower()] += 1
    for toks, first in zip(all_toks, firsts):
        for t, f in zip(toks, first):
            if not t.word or t.raw[0].islower() or t.raw == "I":
                continue
            low = t.raw.lower()
            if (len(t.raw) > 1 and t.raw.isupper()) or not f or midcap[low] >= max(1, lower[low]):
                t.skip = True
            else:
                t.text = low


class _Selector:
    def __init__(self, vocab: Vocab) -> None:
        from nltk.stem import WordNetLemmatizer

        self.vocab = vocab
        self.lem = WordNetLemmatizer()

    def _lemma(self, low: str, pos: str) -> tuple[str, str, int] | None:
        """(lemma, pos, rank) of a dictionary word. The tagged part of speech first; when that
        gives no dictionary word ("abandoned" tagged as an adjective the lists do not have,
        "founded" tagged as a noun) the word is read as a verb form, then as a noun."""
        for p in dict.fromkeys((pos, "verb", "noun", "adj")):
            lemma = self.lem.lemmatize(low, _WN[p])
            rank = self.vocab.rank(lemma)
            if rank and self.vocab.known(lemma, p):
                return lemma, p, rank
        return None

    def _word(self, t: _Tok, tag: str) -> Keyword | None:
        pos = next((p for prefix, p in _TAG_POS if tag.startswith(prefix)), None)
        low = t.text.lower()
        if pos is None or tag.startswith("NNP") or len(low) < 3 or low in _FILLERS or low in self.vocab.stop:
            return None
        found = self._lemma(low, pos)
        if not found:
            return None
        lemma, pos, rank = found
        if lemma in self.vocab.stop or lemma in _FILLERS or lemma in _MODERN_BASICS or self.vocab.is_name(lemma):
            return None
        # "saw" read as a tool, "felt" as a cloth: when the same form is also an inflection of one
        # of the 2000 most common words, it almost always is that word. Not shown.
        for p in ("v", "n"):
            for other in self.vocab.wn._morphy(low, p):
                if other != low and (self.vocab.rank(other) or FAR_HIGH) < NEAR_LOW:
                    return None
        # The tagger called it a noun but the lists know it only as an adjective: trust the lists.
        listed = [name for name, letter in _WN.items() if letter in self.vocab.cefr_table.get(lemma, {})]
        if len(listed) == 1:
            pos = listed[0]
        cefr = self.vocab.cefr(lemma, pos)
        if low != lemma:
            # "exciting" tagged as a form of the rare verb "excite" is still the everyday word
            # "exciting": judge by the easier of the two readings.
            rank = min(rank, self.vocab.rank(low) or rank)
            form_level = self.vocab.cefr(low, pos)
            if form_level and (cefr is None or LEVELS.index(form_level) < LEVELS.index(cefr)):
                cefr = form_level
        tier = tier_of(rank, cefr)
        if tier is None:
            return None
        return Keyword(pos, t.raw, lemma, rank, cefr or estimated_level(rank), est=cefr is None, tier=tier, at=t.at)

    def _phrase(self, text: str, toks: list[_Tok], tags: list[str], i: int) -> Keyword | None:
        """A phrasal verb WordNet knows: verb + particle, with at most two words in between
        ("figure it out"), optionally + one more word ("put up with")."""
        if not tags[i].startswith("VB") or toks[i].skip:
            return None
        verb = self.lem.lemmatize(toks[i].text.lower(), "v")
        for j in range(i + 1, min(i + 4, len(toks))):
            if not toks[j].word or tags[j].startswith("VB"):
                return None
            part = toks[j].text.lower()
            if part in _PARTICLES and (tags[j] == "RP" or (tags[j] == "RB" and j == i + 1 and part in _ADVERB_PARTICLES)):
                lemma, end = f"{verb} {part}", j
                if j + 1 < len(toks) and toks[j + 1].word:
                    longer = f"{lemma} {toks[j + 1].text.lower()}"
                    if self.vocab.senses(longer, "phrase"):
                        lemma, end = longer, j + 1
                if lemma in _EASY_PHRASES or not self.vocab.senses(lemma, "phrase"):
                    return None
                spoken = text[toks[i].at:toks[end].at + len(toks[end].raw)]
                return Keyword("phrase", spoken, lemma, tier=2, at=toks[i].at)
        return None

    def candidates(self, text: str, toks: list[_Tok]) -> list[Keyword]:
        tags = [tag for _, tag in nltk.pos_tag([t.text for t in toks], lang="eng")] if toks else []
        out: dict[str, Keyword] = {}
        phrases = 0
        for i, (t, tag) in enumerate(zip(toks, tags)):
            if not t.word:
                continue
            if phrases < MAX_PHRASES and (ph := self._phrase(text, toks, tags, i)):
                if ph.lemma not in out:
                    out[ph.lemma] = ph
                    phrases += 1
                continue  # "bounce back" is shown as the phrase, not also as "bounce"
            if t.skip:
                continue
            kw = self._word(t, tag)
            if kw and kw.lemma not in out:  # the first time the word is said in the segment
                out[kw.lemma] = kw
        return list(out.values())


def fill_from_neighbours(own: list[list[Keyword]], max_words: int = MAX_WORDS,
                         reach: int = NEAR_REACH) -> list[list[Keyword]]:
    """Free places of segment k are filled with the own words of segments k-1, k+1, k-2, k+2, …
    (nearest first, the earlier one first at equal distance; each neighbour's words in spoken
    order), skipping lemmas already in the list. Borrowed words are copies marked `near` that
    remember their `home` segment: their meaning is the one from that segment, so borrowing
    adds no question to the LLM. Speech has about one hard word per segment; this way the
    learner sees the hard words of the last and next half minute (author's decision, 2026-12-09).
    """
    out: list[list[Keyword]] = []
    for k, mine in enumerate(own):
        row = list(mine[:max_words])
        have = {w.lemma for w in row}
        for d in range(1, reach + 1):
            for j in (k - d, k + d):
                if not 0 <= j < len(own):
                    continue
                for w in own[j]:
                    if len(row) >= max_words:
                        break
                    if w.lemma not in have:
                        have.add(w.lemma)
                        row.append(replace(w, near=True, home=j))
        out.append(row)
    return out


def select_keywords(texts: list[str], vocab: Vocab, max_words: int = MAX_WORDS,
                    window: int = RECENT_WINDOW, reach: int = NEAR_REACH) -> list[list[Keyword]]:
    """For every segment: up to `max_words` key words: its own, in the order they are said, then
    words borrowed from the segments around it (`fill_from_neighbours`; `reach=0` = own only).

    Own words: target words (tier 1) are taken first, the most common first; free places are
    filled from the neighbouring tiers. A word the learner already knows is never used as padding.
    The no-repeat window applies to own words only.
    """
    all_toks = [_tokenize(t) for t in texts]
    _mark_names(all_toks)
    selector = _Selector(vocab)
    shown: list[set[str]] = []
    result: list[list[Keyword]] = []
    for text, toks in zip(texts, all_toks):
        recent = set().union(*shown[-window:]) if window and shown else set()
        cands = [k for k in selector.candidates(text, toks) if k.lemma not in recent]
        cands.sort(key=lambda k: (k.tier, k.rank or 0, k.at))
        picked = sorted(cands[:max_words], key=lambda k: k.at)
        shown.append({k.lemma for k in picked})
        result.append(picked)
    return fill_from_neighbours(result, max_words, reach) if reach else result


# ---- meanings -------------------------------------------------------------------------------

class MeaningCache:
    """Meanings kept on disk: `lemma|pos` (or `lemma|pos@segment`) -> {"zh", "src"} in one JSON file.

    Used twice: per job (a retry costs nothing) and shared between jobs. The shared file holds LLM
    meanings of few-sense words only, plus plain translator meanings of lemmas (those do not depend
    on context, so they are always reusable).
    """

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.data: dict[str, dict] = {}
        if path and path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                log.warning("meaning cache %s is not valid JSON, starting empty", path.name)

    def get(self, key: str, src: str) -> str:
        entry = self.data.get(key)
        return entry["zh"] if entry and entry.get("src") == src and entry.get("zh") else ""

    def put(self, key: str, zh: str, src: str) -> None:
        if src == "mt" and self.get(key, "llm"):
            return  # never replace an in-context meaning with a dictionary one
        self.data[key] = {"zh": zh, "src": src}

    def save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("could not save %s: %s", self.path.name, e)


def context_of(text: str, words: list[Keyword], margin: int = 70) -> str:
    """The part of the segment the LLM needs: from `margin` characters before the first word to
    `margin` after the last, cut at word boundaries. Most of the segment -> all of it."""
    a = max(0, min(k.at for k in words) - margin)
    b = min(len(text), max(k.at + len(k.word) for k in words) + margin)
    if b - a < 0.8 * len(text):
        if a > 0:
            a = text.find(" ", a) + 1 or a
        if b < len(text) and (cut := text.rfind(" ", a, b)) > a:
            b = cut
    else:
        a, b = 0, len(text)
    return " ".join(text[a:b].split())


def add_meanings(texts: list[str], kws: list[list[Keyword]], translator, vocab: Vocab, glosser=None,
                 job_cache: Path | None = None, shared: MeaningCache | None = None,
                 progress: Callable[[str], None] | None = None) -> dict:
    """Fill `zh` and `src` of every key word; returns counts for the log and the package.

    A word with few senses (AMBIG_MAX) gets one meaning per video, asked in the first segment where
    it is shown, and that meaning is shared with later videos. A word with many senses ("pitch",
    "stake") is asked about in every segment where it is shown and is never taken from another
    video. Order of sources: this job's file (a retry costs nothing), the shared file, the LLM
    while its budget lasts, the plain translators for whatever is left.
    """
    job = MeaningCache(job_cache)
    shared = shared or MeaningCache(None)
    stats = {"words": sum(len(ks) for ks in kws), "near": sum(k.near for ks in kws for k in ks),
             "llm": 0, "mt": 0, "reused": 0}

    def slot(i: int, k: Keyword) -> str:  # what one question to the LLM answers
        return k.key if vocab.senses(k.lemma, k.pos) <= AMBIG_MAX else f"{k.key}@{i}"

    # A borrowed word belongs to its home segment: same question, same context, same answer.
    placed = [(k.home if k.near else i, k) for i, ks in enumerate(kws) for k in ks]

    meaning: dict[str, tuple[str, str]] = {}
    ask: dict[str, tuple[int, Keyword]] = {}
    for i, k in placed:
        s = slot(i, k)
        if s in meaning or s in ask:
            continue
        if zh := job.get(s, "llm"):
            meaning[s] = (zh, "llm")
        elif zh := job.get(s, "mt"):
            meaning[s] = (zh, "mt")
        elif s == k.key and (zh := shared.get(s, "llm")):
            meaning[s] = (zh, "llm")
            job.put(s, zh, "llm")
            stats["reused"] += 1
        else:
            ask[s] = (i, k)

    if ask and glosser is not None:
        by_seg: dict[int, list[tuple[str, Keyword]]] = {}
        for s, (i, k) in ask.items():
            by_seg.setdefault(i, []).append((s, k))
        # Spoken order inside a segment, so the request is the same with or without borrowed words.
        groups = [(context_of(texts[i], [k for _, k in sk]), [(s, k.word) for s, k in sorted(sk, key=lambda x: x[1].at)])
                  for i, sk in sorted(by_seg.items())]

        def on_batch(got: dict[str, str]) -> None:  # save after every answer: a crash loses nothing
            for s, zh in got.items():
                job.put(s, zh, "llm")
                if "@" not in s:
                    shared.put(s, zh, "llm")
            job.save()
            shared.save()

        try:
            glosser.gloss(groups, on_batch=on_batch, progress=progress)
        except Exception as e:  # noqa: BLE001 - the LLM must never fail a job
            log.warning("key word LLM failed, the rest goes to the plain translators: %s", e)
        for s in list(ask):
            if zh := job.get(s, "llm"):
                meaning[s] = (zh, "llm")
                del ask[s]

    if ask:  # dictionary meaning of the lemma: the same in every segment and every video
        need: list[str] = []
        for s, (_, k) in ask.items():
            if zh := shared.get(k.key, "mt"):
                meaning[s] = (zh, "mt")
                job.put(s, zh, "mt")
                stats["reused"] += 1
            else:
                need.append(s)
        lemmas = sorted({ask[s][1].lemma for s in need})
        lemma_zh = dict(zip(lemmas, translator.translate_batch(lemmas))) if lemmas else {}
        for s in need:
            k = ask[s][1]
            if zh := (lemma_zh.get(k.lemma) or "").strip():
                meaning[s] = (zh, "mt")
                job.put(s, zh, "mt")
                shared.put(k.key, zh, "mt")
    job.save()
    shared.save()

    for i, k in placed:
        k.zh, k.src = meaning.get(slot(i, k), ("", ""))
        if k.src:
            stats[k.src] += 1
    return stats


def keyword_stage(texts: list[str], nltk_dir: Path, translator, glosser=None, job_cache: Path | None = None,
                  shared: MeaningCache | None = None, progress: Callable[[str], None] | None = None,
                  ) -> tuple[list[list[dict]], dict]:
    """Segment texts in, the package's `kw` lists (and counts) out. Also used to re-key a package."""
    vocab = Vocab(nltk_dir)
    kws = select_keywords(texts, vocab)
    stats = add_meanings(texts, kws, translator, vocab, glosser, job_cache, shared, progress)
    if glosser is not None:
        stats["llm_usage"] = glosser.usage_summary()
    return [[k.to_json() for k in ks if k.zh] for ks in kws], stats  # no meaning, no entry
