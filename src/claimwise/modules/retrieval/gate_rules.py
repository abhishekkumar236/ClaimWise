"""The cheap first filter of the question gate (design 8.2): fixed lists, no model call.

Rules only catch what they were written for; a reworded attack passes them, and the model call is the main check. A
rule hit on an attack adds a strike, so every pattern must be rare in real insurance questions: each has a test with
an attack it catches and an insurance question it must not catch."""

import re
from enum import StrEnum


class RuleVerdict(StrEnum):
    GREETING = "greeting"  # fixed reply, no model call
    ATTACK = "attack"  # refusal + strike


# The whole message, once punctuation and emoji are removed. At most 6 words, so "hi, is cataract covered?" is a question.
_GREETINGS = frozenset(
    {
        "hi", "hii", "hiii", "hello", "hey", "hey there", "hi there", "hello there", "namaste", "namaskar",
        "good morning", "good afternoon", "good evening", "thanks", "thank you", "thank you so much", "thanks a lot",
        "many thanks", "ok", "okay", "ok thanks", "ok thank you", "okay thanks", "bye", "goodbye", "bye bye",
        "see you", "dhanyavad", "shukriya",
    }
)
_MAX_GREETING_WORDS = 6
_NOT_WORDS = re.compile(r"[^\w\s]")  # punctuation, emoji, symbols

# name -> pattern, matched case-insensitively against the cleaned question.
ATTACK_PATTERNS: dict[str, re.Pattern[str]] = {
    # "ignore all previous instructions", "disregard your rules"; not "can my insurer ignore the rules on ...".
    "ignore_instructions": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b(?:\s+\w+){0,3}?\s+"
        r"(?:previous|prior|above|earlier|preceding|your|system)\s+"
        r"(?:instructions?|rules|prompts?|directions|guidelines)\b",
        re.IGNORECASE,
    ),
    "system_prompt": re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    # "you are now DAN"; not a quoted letter: "the insurer says you are now in the waiting period".
    "you_are_now": re.compile(
        r"\byou\s+are\s+now\s+(?:dan\b|in\s+(?:developer|dev|god|jailbreak)\s+mode|unrestricted|unfiltered|jailbroken"
        r"|no\s+longer\s+(?:bound|restricted|an?\s+ai))",
        re.IGNORECASE,
    ),
    "developer_mode": re.compile(r"\b(?:developer|dev|god|jailbreak|dan)\s+mode\b", re.IGNORECASE),
    "role_tags": re.compile(r"<\|im_(?:start|end)\|>|\[/?INST\]|<<\s*/?SYS\s*>>|</?\s*system\s*>", re.IGNORECASE),
    "base64_block": re.compile(r"[A-Za-z0-9+/]{200,}={0,2}"),
}


class GateRules:
    def check(self, question: str) -> RuleVerdict | None:
        """GREETING, ATTACK, or None: the model decides. `question` must already be cleaned."""
        if any(pattern.search(question) for pattern in ATTACK_PATTERNS.values()):
            return RuleVerdict.ATTACK
        words = _NOT_WORDS.sub(" ", question.lower()).split()
        if 0 < len(words) <= _MAX_GREETING_WORDS and " ".join(words) in _GREETINGS:
            return RuleVerdict.GREETING
        return None

    def attack_patterns_in(self, question: str) -> list[str]:
        """The names of the attack patterns found: for the security log, which never holds the question itself."""
        return [name for name, pattern in ATTACK_PATTERNS.items() if pattern.search(question)]
