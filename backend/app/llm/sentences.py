"""Sentence segmentation for claim-level grounding.

Splitting too eagerly is the unsafe direction: a fragment such as
"difficile infection." loses its subject and can be judged (and kept) on its
own, while the start of the sentence is withheld. When in doubt the splitter
keeps text together, so the larger unit is judged and withheld as a whole.
"""

from __future__ import annotations

_TERMINATORS = ".!?"
_CLOSERS = "\"')]"
#: Lower-case tokens that end with a period without ending a sentence.
_ABBREVIATIONS = frozenset(
    {"approx", "dr", "e.g", "etc", "fig", "i.e", "jr", "mr", "mrs", "ms", "prof", "sr", "st", "vs"}
)


def _word_before(text: str, index: int) -> tuple[str, bool]:
    """The letters (and inner periods) before ``index`` and whether they stand alone."""
    start = index
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == "."):
        start -= 1
    standalone = start == 0 or text[start - 1].isspace() or text[start - 1] in "(\"'"
    return text[start:index], standalone


def _period_ends_sentence(text: str, index: int) -> bool:
    """Whether the period at ``index`` ends a sentence."""
    length = len(text)
    following = text[index + 1] if index + 1 < length else ""
    if following.isalnum():
        # Decimal points ("3.5"), dotted abbreviations ("e.g", "b.i.d").
        return False
    word, standalone = _word_before(text, index)
    if standalone and ((len(word) == 1 and word.isupper()) or word.casefold() in _ABBREVIATIONS):
        # Initials and abbreviations: "C. difficile", "Dr. Rao", "vs. baseline".
        # A unit such as "mmol/l." is not standalone and still ends a sentence.
        return False
    ahead = index + 1
    while ahead < length and (text[ahead] in _CLOSERS or text[ahead].isspace()):
        ahead += 1
    # A sentence does not start in lower case: "... approx. two days".
    return not (ahead < length and text[ahead].islower())


def split_claims(text: str) -> list[str]:
    """Split prose into sentences, never on a decimal point, an initial or a semicolon.

    Semicolon-joined clauses stay one claim, so a compound entry such as an
    agent and its denial is judged (and withheld) as a unit.
    """
    claims: list[str] = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\n" or char in "!?" or (char == "." and _period_ends_sentence(text, index)):
            end = index + 1
            while end < length and text[end] in _TERMINATORS + _CLOSERS:
                end += 1
            if text[start:end].strip():
                claims.append(text[start:end].strip())
            start = index = end
            continue
        index += 1
    if text[start:].strip():
        claims.append(text[start:].strip())
    return claims
