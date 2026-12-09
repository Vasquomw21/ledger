# The span matcher of verifier version 3, kept as it ran so tests can compare a
# numeral-free quote's verdict under the current verifier with the verdict it got
# from version 3. The code below must not change: only the docstrings are shortened.
from __future__ import annotations

import re
import unicodedata

MIN_SEGMENT_CHARS = 25
BIG_O_RE = re.compile(r"[Oo]\s*\(\s*[^)]*\)")
MATH_GLYPHS = set("κεǫλσςνμµδ∆θφϕψωρταβγ√∑∏∂ℏ⟨⟩∣∥×·∘≈∼≃≅≤≥≠≪≫∞⊗→∈±∓")


def norm(s: str) -> str:
    """Lowercase, NFKD-decompose, strip to [a-z0-9]."""
    decomposed = unicodedata.normalize("NFKD", s).casefold()
    return re.sub(r"[^a-z0-9]", "", decomposed)


def norm_with_positions(s: str) -> tuple[str, list[int]]:
    """norm(s), plus the index in s of the character each output character came from."""
    out: list[str] = []
    positions: list[int] = []
    for i, ch in enumerate(s):
        for c in unicodedata.normalize("NFKD", ch).casefold():
            if "a" <= c <= "z" or "0" <= c <= "9":
                out.append(c)
                positions.append(i)
    return "".join(out), positions


def _number_continues(raw: str, i: int, step: int) -> bool:
    """True if the number whose edge digit is raw[i] goes on in direction `step`."""
    j = i + step
    if not 0 <= j < len(raw):
        return False
    if raw[j].isdigit():
        return True
    k = j + step
    return raw[j] in ".," and 0 <= k < len(raw) and raw[k].isdigit()


def _found(needle: str, hay: str, raw: str | None,
           positions: list[int] | None) -> bool:
    """Is needle in hay, with a number at either end ending where the source's does?"""
    if raw is None or positions is None or not (
            needle[0].isdigit() or needle[-1].isdigit()):
        return needle in hay
    start = hay.find(needle)
    while start != -1:
        first, last = positions[start], positions[start + len(needle) - 1]
        if not (needle[0].isdigit() and _number_continues(raw, first, -1)) and \
                not (needle[-1].isdigit() and _number_continues(raw, last, 1)):
            return True
        start = hay.find(needle, start + 1)
    return False


def letters(s: str) -> str:
    """Like norm() but also drops digits."""
    return re.sub(r"[0-9]", "", norm(s))


def mathless(s: str) -> str:
    """Drop big-O expressions and maths glyphs, then reduce to letters only."""
    no_big_o = BIG_O_RE.sub(" ", s)
    no_glyphs = "".join(ch for ch in no_big_o if ch not in MATH_GLYPHS)
    return letters(no_glyphs)


def classify_span(span: str, hay: str, hay_letters: str, hay_mathless: str,
                  raw: str | None = None,
                  positions: list[int] | None = None) -> str:
    """Verdict for one contiguous quote span: PASS / PASS* / PASS~ / FAIL / SKIP / EMPTY."""
    needle = norm(span)
    if not needle:
        return "EMPTY"
    if len(needle) < MIN_SEGMENT_CHARS:
        return "SKIP" if _found(needle, hay, raw, positions) else "FAIL"
    if _found(needle, hay, raw, positions):
        return "PASS"
    if re.search(r"\d", span) or re.search(r"\d", needle):
        return "FAIL"
    if letters(span) in hay_letters:
        return "PASS*"
    m = mathless(span)
    if m and m in hay_mathless:
        return "PASS~"
    return "FAIL"
