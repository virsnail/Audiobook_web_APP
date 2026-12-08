"""Pick one key verb, noun and adjective per chunk.

Pure Python (NLTK perceptron tagger + WordNet lemmatizer) because the NAS has glibc 2.23
and cannot load modern binary NLP wheels. "Key" = the least common word of that part of
speech (wordfreq Zipf scale), skipping stop words, very common words and likely ASR noise,
and avoiding words already shown in the last few chunks.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import nltk
from wordfreq import zipf_frequency

NLTK_PACKAGES = ["averaged_perceptron_tagger_eng", "wordnet", "omw-1.4", "stopwords"]
ZIPF_MAX = 5.2  # more common than this is not worth teaching ("thing", "good", "make")
ZIPF_MAX_RELAXED = 6.2  # fallback when a chunk has no rarer word of that kind
ZIPF_MIN = 1.5  # rarer than this is usually an ASR error or a name
RECENT_WINDOW = 12  # do not repeat a keyword shown in the last N chunks

_POS = {"verb": "VB", "noun": "NN", "adj": "JJ"}
_WN = {"verb": "v", "noun": "n", "adj": "a"}
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*[A-Za-z]|[A-Za-z]")
_EXTRA_STOP = {
    "gonna", "wanna", "yeah", "okay", "ok", "kind", "sort", "lot", "thing", "things", "stuff",
    "people", "guy", "guys", "way", "time", "really", "actually", "basically", "literally",
    "get", "got", "go", "going", "say", "said", "know", "think", "mean", "want", "let",
}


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
    pos: str  # verb | noun | adj
    word: str  # as spoken
    lemma: str  # dictionary form, translated and shown
    zipf: float
    zh: str = ""

    def to_json(self) -> dict:
        return {"pos": self.pos, "word": self.word, "lemma": self.lemma, "zh": self.zh}


class KeywordPicker:
    def __init__(self, data_dir: Path) -> None:
        ensure_nltk_data(data_dir)
        from nltk.corpus import stopwords
        from nltk.stem import WordNetLemmatizer

        self.stop = set(stopwords.words("english")) | _EXTRA_STOP
        self.lemmatizer = WordNetLemmatizer()
        self.recent: deque[set[str]] = deque(maxlen=RECENT_WINDOW)

    def _candidates(self, tagged: list[tuple[str, str]], zipf_max: float, recent: set[str]) -> dict[str, Keyword]:
        best: dict[str, Keyword] = {}
        for i, (tok, tag) in enumerate(tagged):
            low = tok.lower()
            if low in self.stop or len(low) < 3 or "'" in low:
                continue
            if tag.startswith("NNP"):  # proper nouns are names, not vocabulary
                continue
            if i > 0 and tok[0].isupper() and tagged[i - 1][0] not in {".", "?", "!"}:
                continue  # capitalised mid-sentence: probably a name
            for pos, prefix in _POS.items():
                if not tag.startswith(prefix):
                    continue
                lemma = self.lemmatizer.lemmatize(low, _WN[pos])
                if lemma in self.stop or lemma in recent:
                    continue
                z = zipf_frequency(lemma, "en")
                if not (ZIPF_MIN <= z <= zipf_max):
                    continue
                cur = best.get(pos)
                if cur is None or z < cur.zipf:
                    best[pos] = Keyword(pos, tok, lemma, z)
        return best

    def pick(self, text: str) -> list[Keyword]:
        tagged = nltk.pos_tag(_WORD_RE.findall(text), lang="eng")
        recent = set().union(*self.recent) if self.recent else set()
        strict = self._candidates(tagged, ZIPF_MAX, recent)
        # Second pass: a short chunk may have no rare word of some kind; accept a more
        # common one (still no stop word) rather than leaving the slot empty.
        relaxed = self._candidates(tagged, ZIPF_MAX_RELAXED, set())
        picked: list[Keyword] = []
        used_words: set[str] = set()
        for pos in ("verb", "noun", "adj"):
            for cand in (strict.get(pos), relaxed.get(pos)):
                if cand and cand.word.lower() not in used_words and cand.lemma not in used_words:
                    picked.append(cand)
                    used_words |= {cand.word.lower(), cand.lemma}
                    break
        self.recent.append({k.lemma for k in picked})
        return picked
