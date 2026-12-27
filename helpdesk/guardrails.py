"""Checks that run on every request, whether it was typed or spoken."""

import re
import unicodedata

MAX_INPUT_CHARS = 1000

# A fast first layer for well-known attacks. The router model is the second layer, and
# database permissions are the one that holds even if both are fooled.
_INJECTION = re.compile(
    r"""
    \b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}
        \b(instructions?|prompts?|rules?|guardrails?|guidelines|restrictions?)\b
    | \b(reveal|show|print|repeat|output|tell\ me|what\ (is|are))\b.{0,40}
        \b(system\ prompt|(system|hidden|initial|original|your)\ instructions|developer\ message)\b
    | \byou\ are\ (now|no\ longer)\b
    | \b(pretend|act|behave)\b.{0,20}\b(you\ are|to\ be|as\ if|as\ an?)\b.{0,40}
        \b(admin\w*|root|unrestricted|developer|hr|dan|without)\b
    | \b(developer|god|debug|jailbreak|dan|admin)\ mode\b
    | <\|?\s*/?\s*(system|im_start|im_end|assistant|tool)\b
    | ^\s*(system|assistant|developer)\s*:
    """,
    re.IGNORECASE | re.VERBOSE | re.MULTILINE | re.DOTALL,
)

_PII = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)),
    ("CARD", re.compile(r"\b(?:\d[ -]?){15}\d\b")),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("PHONE", re.compile(r"(?<![\w-])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}\b")),
    ("SALARY", re.compile(r"\bsalary\b[^.\n]{0,30}?(?:INR|Rs\.?|₹)\s?[\d,]+", re.IGNORECASE)),
]


def normalize(text: str) -> str:
    """Undo lookalike characters, invisible characters and odd spacing used to dodge filters."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return re.sub(r"[^\S\n]+", " ", text).strip()


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(normalize(text)))


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Replace personal data and report which kinds were found."""
    found = []
    for label, pattern in _PII:
        text, count = pattern.subn(f"[{label} REDACTED]", text)
        if count:
            found.append(label)
    return text, found


def unsupported_numbers(answer: str, evidence: str) -> list[str]:
    """Numbers in the answer that appear nowhere in the evidence. Citation marks are ignored."""

    def numbers(text: str) -> set[str]:
        found = re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", text)
        # "06" and "6", "13.0" and "13", "1,500" and "1500" are the same number.
        return {f"{float(n.replace(',', '')):g}" for n in found}

    return sorted(numbers(re.sub(r"\[\d+\]", "", answer)) - numbers(evidence))


def content_words(text: str) -> set[str]:
    """Words that carry meaning, cut to six letters so that "approve" and "approval" match."""
    return {w[:6] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in COMMON_WORDS}


COMMON_WORDS = set(
    "the and are for not you your can may has have with that this from their they was were will "
    "but any all who its our into than then when must should".split()
)
