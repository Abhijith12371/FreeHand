"""Numbers said aloud. “Thirty days” and “eight lakhs” have to count as the 30 and 800000 that go into a form."""
from __future__ import annotations

import re

ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine".split())} | {"oh": 0}
TEENS = {w: i + 10 for i, w in enumerate("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"thousand": 1000, "k": 1000, "lakh": 10 ** 5, "lakhs": 10 ** 5, "lac": 10 ** 5, "lacs": 10 ** 5, "lpa": 10 ** 5,
          "million": 10 ** 6, "crore": 10 ** 7, "crores": 10 ** 7}
WORD = re.compile(r"\d+(?:\.\d+)?|[a-z]+")


def numbers(text: str) -> set[str]:
    """Every number said in the text, as digits. Digits read out one by one also come back joined, as in a phone number."""
    found: set[str] = set()
    groups: list[float] = []  # “ninety eight seven six” is 98, 7, 6
    total, open_, scaled, repeat = 0.0, "", False, 1

    def close() -> None:
        nonlocal total, open_, scaled, repeat
        if groups or scaled:
            values = [total + sum(groups)] if scaled else groups
            found.update(_digits(v) for v in values)
            if len(values) > 1:
                found.add("".join(_digits(v) for v in values))
        groups.clear()
        total, open_, scaled, repeat = 0.0, "", False, 1

    for w in WORD.findall(re.sub(r"(?<=\d),(?=\d)", "", text.lower())):
        if w in ("double", "triple"):
            repeat = 2 if w == "double" else 3
        elif w in ONES:
            if open_ == "tens" and ONES[w]:
                groups[-1] += ONES[w]
            elif open_ == "hundred":
                groups[-1] += ONES[w]
            else:
                groups.extend([ONES[w]] * repeat)
            open_, repeat = "ones", 1
        elif w in TEENS or w in TENS:
            n = TEENS.get(w) or TENS[w]
            if open_ == "hundred":
                groups[-1] += n
            else:
                groups.append(n)
            open_ = "tens" if w in TENS else "ones"
        elif w == "hundred" and groups:
            groups[-1] *= 100
            open_ = "hundred"
        elif w in SCALES and groups:
            total += groups.pop() * SCALES[w]
            open_, scaled = "", True
        elif w[0].isdigit():
            close()
            groups.append(float(w))
            open_ = "digits"
        elif not (w == "and" and open_ in ("hundred", "")):
            close()
    close()
    return found


def _digits(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)
