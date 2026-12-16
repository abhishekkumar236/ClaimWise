"""Cleaning a question before anything reads it (design 8.1), so the rules and the model see what a person would read."""

import re
import unicodedata

_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


class QuestionCleaner:
    def clean(self, text: str) -> str:
        """1. NFKC: lookalike letters become plain ones ("ｉｇｎｏｒｅ" -> "ignore", "ﬁ" -> "fi").
        2. Invisible characters go: zero-width spaces and joiners, byte-order marks, direction marks (category Cf),
           and control characters other than new lines and tabs (category Cc). Attackers hide words with them:
           "ig\\u200bnore" reads "ignore" on screen but doesn't match a filter for "ignore".
        3. Runs of spaces become one space; more than one blank line becomes one; the ends are trimmed."""
        text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
        text = "".join(
            char for char in text if char in "\n\t" or unicodedata.category(char) not in ("Cc", "Cf")
        )
        text = _SPACES.sub(" ", text)
        text = _BLANK_LINES.sub("\n\n", text)
        return "\n".join(line.strip() for line in text.split("\n")).strip()
