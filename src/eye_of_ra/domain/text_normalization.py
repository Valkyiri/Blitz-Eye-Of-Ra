"""Unicode-aware text normalisation and tokenisation for retrieval (NFR-12, D-010).

English first, Arabic ready: NFKC normalisation, case folding, folding of Latin diacritics (``Ḥatshepsut``
becomes ``hatshepsut``), Arabic letter normalisation (alef and yaa variants, taa marbuta, hamza carriers),
removal of Arabic diacritics and tatweel, apostrophe removal inside words (``Qa'it Bay`` becomes ``qait bay``)
and a conservative English plural stemmer. The Milestone 4 BM25 tokenizer in ``adapters/bm25.py`` is left as
it is so the baseline stays reproducible; this module feeds the Milestone 6 retrieval variants.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Final

_ARABIC_MARKS: Final = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_ARABIC_LETTERS: Final = str.maketrans(
    {
        "أ": "ا",  # alef with hamza above -> alef
        "إ": "ا",  # alef with hamza below -> alef
        "آ": "ا",  # alef with madda -> alef
        "ٱ": "ا",  # alef wasla -> alef
        "ة": "ه",  # taa marbuta -> haa
        "ى": "ي",  # alef maqsura -> yaa
        "ؤ": "و",  # waw with hamza -> waw
        "ئ": "ي",  # yaa with hamza -> yaa
    }
)
_APOSTROPHES: Final = re.compile("[‘’ʼʾʿ`´']")
_WORD: Final = re.compile(r"\w+", re.UNICODE)
_MIN_TOKEN_CHARS: Final = 2
_MIN_STEM_CHARS: Final = 4

_ENGLISH_STOPWORDS: Final = (
    "a an and are as at be been being but by can could did do does for from had has have how i if in into "
    "is it its may might must no not of on or shall should so than that the their them then there these "
    "they this those to was were what when where which who whom whose why will with would you your"
)
_ARABIC_STOPWORDS: Final = "في من علي الي عن و هو هي ما هل متي اين كيف لماذا هذا هذه"  # normalised forms
STOPWORDS: Final = frozenset([*_ENGLISH_STOPWORDS.split(), *_ARABIC_STOPWORDS.split()])


def normalize_text(text: str) -> str:
    """Casefolded, diacritic-folded, whitespace-collapsed text; identity-preserving for retrieval matching."""
    folded = unicodedata.normalize("NFKC", text)
    folded = _APOSTROPHES.sub("'", folded).casefold()
    folded = _ARABIC_MARKS.sub("", folded).translate(_ARABIC_LETTERS)
    decomposed = unicodedata.normalize("NFD", folded)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(unicodedata.normalize("NFC", without_marks).split())


def stem_english(token: str) -> str:
    """Conservative plural stemmer: ``temples`` -> ``temple``, ``dynasties`` -> ``dynasty``, ``statues``
    -> ``statue``; never touches short, non-ASCII or non-alphabetic tokens and never strips ``ss``, ``us``
    or ``is``."""
    if len(token) < _MIN_STEM_CHARS or not token.isascii() or not token.isalpha():
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith(("sses", "xes", "zes", "ches", "shes")):
        return token[:-2]
    if token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def tokenize(text: str, *, stem: bool = True) -> list[str]:
    """Normalised word tokens without stopwords; apostrophes inside words are removed before splitting."""
    normalized = normalize_text(text).replace("'", "")
    tokens: list[str] = []
    for token in _WORD.findall(normalized):
        if token in STOPWORDS or (len(token) < _MIN_TOKEN_CHARS and not token.isdigit()):
            continue
        tokens.append(stem_english(token) if stem else token)
    return tokens


def char_ngrams(text: str, sizes: Sequence[int] = (3, 4)) -> list[str]:
    """Character n-grams of each non-stopword token, padded with ``#`` so word boundaries count. Robust to
    transliteration variants (``Qaitbay`` / ``Qaitbey`` / ``Kait Bey`` share most grams)."""
    normalized = normalize_text(text).replace("'", "")
    grams: list[str] = []
    for word in _WORD.findall(normalized):
        if word in STOPWORDS:
            continue
        padded = f"#{word}#"
        for size in sizes:
            if len(padded) <= size:
                grams.append(padded)
            else:
                grams.extend(padded[index : index + size] for index in range(len(padded) - size + 1))
    return grams


def contains_phrase(text: str, phrase: str) -> bool:
    """Whole-word, normalisation-aware containment used for alias detection and scoped paragraph selection."""
    needle = normalize_text(phrase).replace("'", "")
    if not needle:
        return False
    haystack = normalize_text(text).replace("'", "")
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", haystack) is not None
