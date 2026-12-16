"""Exact references in a question (design 9.3, D31): found by code, never by the model, because a pattern is free and
never misses one. When a question has one, keyword lists count more in the merge (D33), since meaning search is weak
at codes like "64VB"."""

import re

_REFERENCES = [
    # Section 45, Sec. 64VB, sec 41A, s. 64VB (but not "s 5": too loose)
    re.compile(r"\b(?:section|sec\.?|s\.)\s*\d+[a-z]{0,3}\b", re.IGNORECASE),
    re.compile(r"\bclause\s*\d+(?:\.\d+)*[a-z]?\b", re.IGNORECASE),  # Clause 5.2.1
    re.compile(r"\b(?:regulation|reg\.)\s*\d+[a-z]?\b", re.IGNORECASE),  # Regulation 9
    re.compile(r"\b(?:article|rule)\s*\d+[a-z]?\b", re.IGNORECASE),  # Rule 3A
    # Circular / file numbers: capital letters, then 2+ more parts joined by "/": IRDAI/HLT/REG/CIR/194/2024
    re.compile(r"\b[A-Z][A-Z0-9.&-]+(?:/[A-Za-z0-9.&()-]+){2,}"),
]


class ReferencePatterns:
    def find(self, question: str) -> list[str]:
        """Every exact reference, in the order found. "What does Section 64VB say?" -> ["Section 64VB"]"""
        found: list[tuple[int, str]] = []
        for pattern in _REFERENCES:
            found.extend((match.start(), match.group(0)) for match in pattern.finditer(question))
        return [text for _, text in sorted(found)]
