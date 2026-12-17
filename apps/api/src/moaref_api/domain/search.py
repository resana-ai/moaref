"""Search that forgives how people type in Iran: Persian letter variants, ZWNJ, Persian digits and
Finglish (``barnamenevis`` finds «برنامه‌نویس»).

Both sides reduce to a consonant skeleton — vowels and the letters that often stand for vowels
(ا و ی ه, and a e i o u y w v h) drop out, digraphs fold (kh → x, sh → s, gh/q → g) — so the
match is fuzzy by design. It only ranks and filters what the caller may already see.
"""

import re
from collections.abc import Callable

from moaref_common.persian import search_key

_PERSIAN = {
    "ب": "b", "پ": "p", "ت": "t", "ط": "t", "ث": "s", "س": "s", "ص": "s", "ش": "s",
    "ج": "j", "چ": "c", "خ": "x", "د": "d", "ذ": "z", "ز": "z", "ژ": "z", "ض": "z", "ظ": "z",
    "ر": "r", "ف": "f", "ق": "g", "غ": "g", "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n",
}  # fmt: skip
_DIGRAPHS = (("kh", "x"), ("ch", "c"), ("sh", "s"), ("zh", "z"), ("gh", "g"), ("q", "g"))
_DROP_LATIN = re.compile(r"[aeiouywvh]")
_REPEATS = re.compile(r"(.)\1+")


def skeleton(text: str) -> str:
    return _skeleton(search_key(text))


def _skeleton(folded: str) -> str:
    out = []
    for char in folded:
        if char in _PERSIAN:
            out.append(_PERSIAN[char])
        elif char.isascii() and char.isalnum():
            out.append(char)
        elif char.isspace():
            out.append(" ")
    latin = "".join(out)
    for digraph, single in _DIGRAPHS:
        latin = latin.replace(digraph, single)
    latin = _DROP_LATIN.sub("", latin)
    return _REPEATS.sub(r"\1", latin)


def matcher(query: str) -> Callable[[str], bool]:
    """Fold each query word once, with inexpensive literal-only terms first."""
    terms = [(word, skeleton(word).replace(" ", "")) for word in search_key(query).split()]
    terms.sort(key=lambda item: len(item[1]) >= 2)

    def check(text: str) -> bool:
        haystack = search_key(text)
        bones = None
        for word, shape in terms:
            if word in haystack:
                continue
            if len(shape) < 2:
                return False
            if bones is None:
                bones = _skeleton(haystack).replace(" ", "")
            if shape not in bones:
                return False
        return True

    return check


def matches(query: str, text: str) -> bool:
    """Every word of the query appears in the text, literally or by skeleton."""
    return matcher(query)(text)
