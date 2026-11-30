from __future__ import annotations

import re

from src.models import Confidentiality

_RESTRICTED_PATTERNS = [
    re.compile(r"should not be shared outside", re.IGNORECASE),
    re.compile(r"do not share (this|these)", re.IGNORECASE),
    re.compile(r"\bconfidential\b", re.IGNORECASE),
    re.compile(r"\brestricted\b", re.IGNORECASE),
]


def detect_confidentiality(text: str) -> Confidentiality:
    for pattern in _RESTRICTED_PATTERNS:
        if pattern.search(text):
            return Confidentiality.RESTRICTED
    return Confidentiality.STANDARD
