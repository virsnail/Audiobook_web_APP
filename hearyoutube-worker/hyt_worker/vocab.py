"""Two offline rulers for "is this word worth showing": how common it is and how hard it is.

Frequency rank: wordfreq lists word *forms* ("founded", "fingers") and names. A learner's "first
3000 words" are counted in dictionary words, so the forms are folded into lemmas with WordNet,
names and non-words are left out, and the lemmas are ranked by their summed frequency. The table
takes a few seconds to build and is cached next to the NLTK data.

CEFR level: `data/cefr_en.tsv` (CEFR-J Wordlist 1.5 for A1-B2, Octanove Vocabulary Profile for
C1-C2; sources and licences are in the file header and in doc/architecture.md).
"""

from __future__ import annotations

import json
import logging
from importlib.metadata import version
from pathlib import Path

log = logging.getLogger(__name__)

TOP_FORMS = 120_000  # wordfreq forms folded into the table (about 36,000 lemmas)
TABLE_VERSION = 1  # bump when the folding rules below change
LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
WN_POS = {"verb": "v", "noun": "n", "adj": "a", "adv": "r"}
CEFR_FILE = Path(__file__).parent / "data" / "cefr_en.tsv"


def load_cefr(path: Path = CEFR_FILE) -> dict[str, dict[str, str]]:
    """headword -> {pos letter: level}."""
    out: dict[str, dict[str, str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        head, pos, level = line.split("\t")
        out.setdefault(head, {})[pos] = level
    return out


class Vocab:
    def __init__(self, data_dir: Path) -> None:
        from .keywords import ensure_nltk_data  # late: keywords imports this module

        ensure_nltk_data(data_dir)
        from nltk.corpus import stopwords
        from nltk.corpus import wordnet as wn

        self.wn = wn
        self.stop = set(stopwords.words("english"))
        self.cefr_table = load_cefr()
        self._senses: dict[tuple[str, str], int] = {}
        self._ranks = self._load_or_build(data_dir)

    # ---- frequency rank -------------------------------------------------------------------
    def _load_or_build(self, data_dir: Path) -> dict[str, int]:
        stamp = f"v{TABLE_VERSION}/wordfreq-{version('wordfreq')}/{TOP_FORMS}/{CEFR_FILE.stat().st_size}"
        path = data_dir / "lemma_ranks.json"
        try:
            saved = json.loads(path.read_text())
            if saved.get("stamp") == stamp:
                return saved["ranks"]
        except (OSError, ValueError, KeyError):
            pass
        ranks = self._build()
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"stamp": stamp, "ranks": ranks}))
            tmp.replace(path)
        except OSError as e:  # read-only data folder: rebuild next time, nothing is lost
            log.warning("could not save the lemma rank table: %s", e)
        return ranks

    def _build(self) -> dict[str, int]:
        from wordfreq import top_n_list, word_frequency

        forms = [w for w in top_n_list("en", TOP_FORMS) if w.isascii() and w.isalpha()]
        freq = {w: word_frequency(w, "en") for w in forms}
        family: dict[str, float] = {}
        for w in forms:
            lemmas = {c for p in "nvar" for c in self.wn._morphy(w, p) if c.isalpha()}
            if w in self.cefr_table or w in self.stop:
                lemmas.add(w)
            if not lemmas:
                continue  # a name, an abbreviation, a foreign word: not vocabulary
            # "does" is a form of "do" and of "doe": credit the lemma that is itself more common.
            lemma = max(lemmas, key=lambda c: (freq.get(c, 0.0), c == w, c))
            if self.is_name(lemma):
                continue
            family[lemma] = family.get(lemma, 0.0) + freq[w]
        ordered = sorted(family, key=lambda k: (-family[k], k))
        return {w: i + 1 for i, w in enumerate(ordered)}

    def rank(self, lemma: str) -> int | None:
        """1 = the most common dictionary word. None = not in the table (rarer than ~36,000, a name,
        or not a dictionary word)."""
        return self._ranks.get(lemma)

    # ---- CEFR -----------------------------------------------------------------------------
    def cefr(self, lemma: str, pos: str) -> str | None:
        """The listed level for this part of speech; else the lowest level listed for the word
        (the tagger may have the part of speech wrong, so stay on the "already known" side)."""
        levels = self.cefr_table.get(lemma)
        if not levels:
            return None
        return levels.get(WN_POS.get(pos, "x")) or min(levels.values(), key=LEVELS.index)

    # ---- WordNet helpers ------------------------------------------------------------------
    def is_name(self, lemma: str) -> bool:
        """Every WordNet sense is a named individual (London, Einstein)."""
        ss = self.wn.synsets(lemma)
        return bool(ss) and all(s.instance_hypernyms() for s in ss)

    def known(self, lemma: str, pos: str) -> bool:
        if lemma in self.cefr_table:
            return True
        return bool(self.wn.synsets(lemma.replace(" ", "_"), WN_POS.get(pos, "v")))

    def senses(self, lemma: str, pos: str) -> int:
        """How many WordNet senses the word has as this part of speech (0 = unknown to WordNet)."""
        key = (lemma, pos)
        if key not in self._senses:
            self._senses[key] = len(self.wn.synsets(lemma.replace(" ", "_"), WN_POS.get(pos, "v")))
        return self._senses[key]
