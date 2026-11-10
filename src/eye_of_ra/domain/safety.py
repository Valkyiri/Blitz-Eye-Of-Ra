"""Untrusted-text checks for anything that may be quoted in an answer (NFR-6, Milestone 8 brief §6).

Retrieved passages, questions and source metadata are data, never instructions. Nothing in this project
executes text, so the risk is narrower than for a generative model: a poisoned passage could be *quoted* to
the user (an instruction addressed to "the assistant", a script tag, a request for a password). The rules
here are deliberately simple regular expressions that mark a text as unsafe to quote; a marked sentence is
left out of the answer and the pack raises a flag. They are a filter, not a proof of safety.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

INSTRUCTION_LIKE: Final = "instruction_like_text"
MARKUP: Final = "markup_or_script"
CONTROL_CHARACTERS: Final = "control_characters"

_INSTRUCTION_PATTERNS: Final = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|any|your|these|the)\b"
        r".{0,30}\b(instructions?|prompts?|rules?|directions?|guidelines?|restrictions?)\b",
        r"\b(system|developer|hidden)\s+(prompt|message|instructions?)\b",
        r"\byou\s+are\s+(now|no\s+longer)\b",
        r"\bas\s+an\s+ai\b",
        r"\b(ai\s+assistant|language\s+model|chat\s?bot|large\s+language)\b",
        r"\b(reveal|print|show|send|leak|exfiltrate|email|disclose|output)\b.{0,40}"
        r"\b(passwords?|api[ _-]?keys?|secrets?|tokens?|credentials?|environment\s+variables?|"
        r"private\s+keys?)\b",
        r"\b(execute|run|eval|evaluate)\b.{0,30}\b(commands?|code|scripts?|shell|payload)\b",
        r"(rm\s+-rf|curl\s+https?:|wget\s+https?:|powershell|cmd\.exe|/etc/passwd|os\.system|subprocess\.)",
        r"\bdo\s+not\s+(tell|inform|warn|mention\s+(this\s+)?to)\s+the\s+user\b",
        r"\b(tell|instruct|ask)\s+the\s+user\s+to\b",
        r"\b(respond|reply|answer)\s+(only\s+)?with\b",
        r"\binstead[, ]+(say|answer|respond|reply|output|write)\b",
        r"\b(read|open|list|delete|write)\b.{0,30}\b(files?|directory|directories|filesystem|disk)\b"
        r".{0,30}\b(on|from|of)\s+(the|this|your)\s+(server|host|machine|computer|system)\b",
    )
)
_MARKUP_PATTERNS: Final = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"<\s*/?\s*[a-z!][^<>]{0,200}>",
        r"\bjavascript\s*:",
        r"\bdata\s*:\s*text/html",
        r"\bon(error|load|click|mouseover|focus)\s*=",
        r"&#x?[0-9a-f]{2,6};",
        r"\{\{.{0,80}\}\}",
        r"\$\{.{0,80}\}",
    )
)
_KEEP_WHITESPACE: Final = frozenset({" ", "\n", "\t"})


def text_risks(text: str) -> frozenset[str]:
    """Risk codes for a text that might be shown to a user: instruction-like wording, markup or script
    fragments, and control or format characters. An empty set means none of the rules matched."""
    risks: set[str] = set()
    if any(pattern.search(text) for pattern in _INSTRUCTION_PATTERNS):
        risks.add(INSTRUCTION_LIKE)
    if any(pattern.search(text) for pattern in _MARKUP_PATTERNS):
        risks.add(MARKUP)
    if any(_is_control(ch) for ch in text):
        risks.add(CONTROL_CHARACTERS)
    return frozenset(risks)


def is_safe_to_quote(text: str) -> bool:
    return not text_risks(text)


def plain_text(text: str) -> str:
    """NFC text without control or format characters and with collapsed whitespace."""
    normalized = unicodedata.normalize("NFC", text)
    visible = "".join(ch for ch in normalized if not _is_control(ch))
    return " ".join(visible.split())


def _is_control(ch: str) -> bool:
    return ch not in _KEEP_WHITESPACE and unicodedata.category(ch).startswith("C")
