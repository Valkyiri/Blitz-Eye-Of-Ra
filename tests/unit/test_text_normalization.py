"""Unicode-aware normalisation and tokenisation (NFR-12, D-010). All strings are synthetic test inputs."""

from __future__ import annotations

from eye_of_ra.domain.text_normalization import (
    STOPWORDS,
    char_ngrams,
    contains_phrase,
    normalize_text,
    stem_english,
    tokenize,
)


def test_normalize_folds_case_diacritics_and_apostrophes() -> None:
    assert normalize_text("Ḥatshepsut’s   Temple") == "hatshepsut's temple"
    assert normalize_text("Qa’it Bay") == "qa'it bay"
    assert normalize_text("Égypte") == "egypte"


def test_normalize_arabic_letters_and_strips_diacritics() -> None:
    # alef with hamza, taa marbuta and harakat collapse to their base forms
    assert normalize_text("قَلْعَة قَايْتْبَاي") == "قلعه قايتباي"
    assert normalize_text("أبو الهول") == "ابو الهول"
    assert normalize_text("مصــــر") == "مصر"  # tatweel removed


def test_tokenize_drops_stopwords_joins_apostrophes_and_stems_plurals() -> None:
    assert tokenize("What are the Sphinx's temples?") == ["sphinx", "temple"]
    assert tokenize("Qa'it Bay built the citadels") == ["qait", "bay", "built", "citadel"]
    assert tokenize("dynasties statues glasses", stem=False) == ["dynasties", "statues", "glasses"]
    assert tokenize("dynasties statues glasses") == ["dynasty", "statue", "glass"]
    assert "the" in STOPWORDS and "في" in STOPWORDS


def test_stemmer_is_conservative() -> None:
    assert stem_english("isis") == "isis"
    assert stem_english("bus") == "bus"
    assert stem_english("this") == "this"
    assert stem_english("abu") == "abu"
    assert stem_english("أبو") == "أبو"


def test_tokenize_keeps_arabic_words_and_digits() -> None:
    tokens = tokenize("متى بنيت قلعة قايتباي في 1477؟")
    assert tokens == ["بنيت", "قلعه", "قايتباي", "1477"]


def test_char_ngrams_overlap_across_transliteration_variants() -> None:
    a = set(char_ngrams("Qaitbay"))
    b = set(char_ngrams("Qaitbey"))
    c = set(char_ngrams("Hatshepsut"))
    assert len(a & b) / len(a | b) > 0.3
    assert not a & c
    assert "#qai" in a and "bay#" in a


def test_contains_phrase_is_whole_word_and_normalised() -> None:
    assert contains_phrase("the Temple of Hatshepsut rises in three terraces", "temple of hatshepsut")
    assert contains_phrase("Fort Qaitbey stands on Pharos", "Fort Qa’itbey")  # apostrophes are joined
    assert contains_phrase("Sphinxes are mythical", "Sphinx") is False
    assert contains_phrase("أبو الهول تمثال", "ابو الهول")
    assert contains_phrase("anything", "") is False
