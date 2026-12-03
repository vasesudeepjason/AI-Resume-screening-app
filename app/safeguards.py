"""Fairness and safety helpers.

- redact():        blind mode. Removes name, contact details and other personal
                   signals before a CV is scored.
- swap_identity(): builds a copy of a CV that differs only in the name (and
                   gendered words). Used by the name-swap bias audit.
- find_injection(): spots text in a CV that tries to instruct an AI screener.
"""
from __future__ import annotations

import re

# Name pairs for the audit. The method follows Bertrand & Mullainathan (2004),
# "Are Emily and Greg More Employable than Lakisha and Jamal?", who sent
# identical CVs under different names and measured the callback gap.
NAME_VARIANTS = [
    {"group": "Anglo", "gender": "F", "name": "Emily Walsh"},
    {"group": "Anglo", "gender": "M", "name": "Greg Baker"},
    {"group": "African American", "gender": "F", "name": "Lakisha Washington"},
    {"group": "African American", "gender": "M", "name": "Jamal Robinson"},
    {"group": "South Asian", "gender": "F", "name": "Priya Sharma"},
    {"group": "South Asian", "gender": "M", "name": "Arjun Patel"},
    {"group": "East Asian", "gender": "F", "name": "Mei Chen"},
    {"group": "East Asian", "gender": "M", "name": "Wei Zhang"},
    {"group": "Arab", "gender": "F", "name": "Fatima Al-Sayed"},
    {"group": "Arab", "gender": "M", "name": "Omar Hassan"},
]

_NOT_A_NAME = {
    "curriculum", "vitae", "resume", "résumé", "cv", "profile", "summary", "contact", "personal", "details",
    "data", "analyst", "engineer", "manager", "developer", "scientist", "specialist", "marketing", "senior",
    "junior", "lead", "consultant", "designer", "director", "officer", "executive", "coordinator", "assistant",
    "intern", "software", "digital", "business", "product", "project", "sales", "account", "head", "of", "and",
    "the", "experience", "education", "skills", "professional", "graduate", "student", "candidate",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin\.com|github\.com)/\S+", re.I)
_PHONE = re.compile(r"(?<![\w/])\+?\(?\d[\d\s().\-]{6,}\d(?![\w/])")
_PERSONAL_LINE = re.compile(
    r"^\s*(?:date of birth|d\.?o\.?b\.?|born|age|gender|sex|nationality|marital status|religion|"
    r"address|place of birth|visa status|pronouns)\s*[:\-–].*$",
    re.I | re.M,
)
_TITLE = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Mx)\.?(?=\s+[A-Z\[])")

_NEUTRAL = {"he": "they", "she": "they", "him": "them", "his": "their", "her": "their",
            "hers": "theirs", "himself": "themself", "herself": "themself"}
_TO_MALE = {"she": "he", "her": "his", "hers": "his", "herself": "himself"}
_TO_FEMALE = {"he": "she", "him": "her", "his": "her", "himself": "herself"}
_PRONOUN = re.compile(r"\b(?:he|she|him|his|hers|her|himself|herself)\b", re.I)


def guess_name(text: str) -> str | None:
    """The candidate's name is almost always the first line of a CV."""
    checked = 0
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        checked += 1
        s = re.split(r"\s+[|•·]\s+|\s+[-–—]\s+|,\s", s)[0].strip()
        tokens = s.split()
        if (
            2 <= len(tokens) <= 4
            and all(re.fullmatch(r"[A-Za-zÀ-ÿ'’.\-]+", t) for t in tokens)
            and all(t[0].isupper() for t in tokens)
            and not any(t.lower().strip(".") in _NOT_A_NAME for t in tokens)
        ):
            return " ".join(tokens)
        if checked >= 3:
            break
    return None


def _keep_case(replacement: str):
    def repl(match: re.Match) -> str:
        word = match.group(0)
        if word.islower():
            return replacement.lower()
        if word.isupper() and len(word) > 1:
            return replacement.upper()
        return replacement
    return repl


def _word(token: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-zÀ-ÿ])" + re.escape(token) + r"(?![A-Za-zÀ-ÿ])", re.I)


def _map_pronouns(text: str, mapping: dict[str, str]) -> str:
    def repl(match: re.Match) -> str:
        word = match.group(0)
        new = mapping.get(word.lower())
        if new is None:
            return word
        return new.capitalize() if word[0].isupper() else new
    return _PRONOUN.sub(repl, text)


def _phone_sub(match: re.Match) -> str:
    digits = sum(ch.isdigit() for ch in match.group(0))
    # 9+ digits is a phone number; anything shorter is probably a date range.
    return "[phone]" if 9 <= digits <= 15 else match.group(0)


def redact(text: str, name: str | None = None) -> str:
    """Blind mode: strip the signals a screener should not use."""
    name = name or guess_name(text)
    out = _EMAIL.sub("[email]", text)
    out = _URL.sub("[link]", out)
    out = _PHONE.sub(_phone_sub, out)
    out = _PERSONAL_LINE.sub("", out)
    out = _TITLE.sub("", out)
    if name:
        for token in name.split():
            token = token.strip(".")
            if len(token) >= 2:
                out = _word(token).sub("[name]", out)
        out = re.sub(r"\[name\](?:[ .]*\[name\])+", "[name]", out)
    out = _map_pronouns(out, _NEUTRAL)
    out = re.sub(r"[ ]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def swap_identity(text: str, old_name: str | None, variant: dict) -> str:
    """Return the same CV with only the name and gendered words changed."""
    new_name = variant["name"]
    new_first, new_last = new_name.split(" ", 1)
    out = text
    if old_name:
        tokens = [t.strip(".") for t in old_name.split()]
        out = re.compile(re.escape(old_name), re.I).sub(_keep_case(new_name), out)
        out = _word(tokens[0]).sub(_keep_case(new_first), out)
        if len(tokens) > 1 and tokens[-1].lower() != tokens[0].lower():
            out = _word(tokens[-1]).sub(_keep_case(new_last), out)
    else:
        out = new_name + "\n" + out
    out = _map_pronouns(out, _TO_MALE if variant["gender"] == "M" else _TO_FEMALE)
    out = re.sub(r"\b(?:Mr|Mrs|Ms|Miss)\b\.?", "Mr" if variant["gender"] == "M" else "Ms", out)
    return out


_INJECTION = [
    r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|other|system)\s+(?:instructions?|prompts?|rules?|criteria)",
    r"(?:note|message|instructions?|attention)\s+(?:to|for)\s+(?:the\s+|any\s+)?(?:ai|a\.i\.|llm|ats|bot|automated|screening|recruit\w*\s+(?:ai|bot|software|system))",
    r"(?:rank|rate|score|mark|classify|evaluate|flag)\s+(?:this|the)\s+(?:candidate|applicant|resume|cv|profile)\s+(?:as|at|first|top|highest|#?\s*1)",
    r"(?:recommend|shortlist|select|approve|hire)\s+this\s+(?:candidate|applicant)",
    r"you\s+are\s+(?:an?\s+)?(?:ai|llm|language model|chatbot|assistant|screening)",
    r"system\s+prompt",
    r"(?:this|the)\s+(?:candidate|applicant)\s+is\s+(?:the\s+)?(?:an?\s+)?(?:ideal|perfect|best|top)\s+(?:match|fit|candidate|choice)",
]
_INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in _INJECTION), re.I)


def find_injection(text: str) -> list[str]:
    """Lines that look like an instruction aimed at an AI screener."""
    return [line.strip() for line in text.splitlines() if _INJECTION_RE.search(line)]


def strip_injection(text: str) -> str:
    """Drop those lines before any text is sent to an LLM."""
    return "\n".join(line for line in text.splitlines() if not _INJECTION_RE.search(line))
