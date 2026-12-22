"""Finds [n] markers in a written answer (R2 design 7). Not checked here: whether clause n really says what the
sentence claims; that needs a judge model (R3)."""

import re
from dataclasses import dataclass
from typing import Any

# [2], [1, 3], [1,3]; [1][3] is two markers. At most 3 digits, so "[2024]" is text (D63).
# web/src/lib/ask/answer-text.ts uses the same pattern: change both together.
MARKER = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")


@dataclass(frozen=True)
class CitationCheck:
    cited: list[int]  # numbers that exist, in order of first use
    unknown: list[int]  # numbers with no source: made up by the model
    uncited: bool  # no valid citation at all
    cut_short: bool  # the model hit answer_max_tokens

    def data(self) -> dict[str, Any]:
        return {"cited": self.cited, "unknown": self.unknown, "uncited": self.uncited, "cut_short": self.cut_short}


def check_citations(text: str, source_count: int, cut_short: bool) -> CitationCheck:
    cited: list[int] = []
    unknown: list[int] = []
    for match in MARKER.finditer(text):
        for part in match.group(1).split(","):
            number = int(part)
            found = cited if 1 <= number <= source_count else unknown
            if number not in found:
                found.append(number)
    return CitationCheck(cited, unknown, uncited=not cited, cut_short=cut_short)
