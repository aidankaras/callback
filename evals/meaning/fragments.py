"""Rewrite a fact told in sentences the way callback stores one: a resume fragment.

The rule drops the subject "I" and changes nothing else. "I was" goes whole before a role. Where
someone or something else is the subject up to there, a semicolon takes the place of ", and I" or
", where I", so that the person's part isn't told of them. The closing full stop goes too. An "I"
that shares its verb with another person, or that a clause can't lose, stays.
"""

from __future__ import annotations

import re

# "I was one of four carpenters": the role can stand alone. "I was given the harder cases" can't.
_ROLE = r"(?=(?:one|on the|its|duty|responsible|an?)\b)"
_RULES = (
    (re.compile(rf"(?:,? and|;) I was {_ROLE}"), "; "),
    (re.compile(r"(?:,? and|;) I (?=[a-z])"), "; "),
    (re.compile(r", where I (?=[a-z])"), "; "),
    (re.compile(r", but I (?=[a-z])"), ", but "),
    (re.compile(rf"(?:(?<=^)|(?<=[.:] ))I was {_ROLE}"), ""),
    (re.compile(r"(?:(?<=^)|(?<=[.:] ))I (?=[a-z])"), ""),
)
# "In my last year I also showed": an opening that says when or where, and then the person.
_OPENING = re.compile(
    r"((?:^|(?<=\. ))(?:At|In|Into|On|For|Of|Over|During|Between|Every|Last|Two evenings|Together|"
    r"Saturdays|As|Whenever|The same)\b(?:(?!\bbecause\b)[^.;])*?,?) I (?=[a-z])"
)
# Two people share the verb, so "and I" isn't where a new clause begins.
_SHARED = re.compile(r"\b(brother|son|developer|colleagues) and I\b")


def fragment(fact: str) -> str:
    text = _SHARED.sub(r"\1 and _I_", fact)
    text = _OPENING.sub(r"\1 ", text)
    for pattern, put in _RULES:
        text = pattern.sub(put, text)
    text = re.sub(r"(^|(?<=\. ))([a-z])", lambda m: m[2].upper(), text)
    return text.replace("_I_", "I").removesuffix(".")


def sentence(text: str) -> str:
    """The other way round, for a fragment that opens with what the person did."""
    return f"I {text[0].lower()}{text[1:]}."
