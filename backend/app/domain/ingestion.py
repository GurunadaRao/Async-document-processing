"""Turning a document's text into passages that may be sent to an AI provider. No I/O."""

import re
from dataclasses import dataclass

# About 4 characters a token: passages of about 800 tokens that overlap by about 100.
PASSAGE_CHARS = 3200
OVERLAP_CHARS = 400
MAX_PASSAGES = 2000

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# A run of digits with the usual separators. Only runs of 10 to 13 digits are phone numbers.
_DIGITS = re.compile(r"(?<![\w/])\+?\(?\d(?:[ \t().-]{0,2}\d)+(?![\w/])")


@dataclass(frozen=True)
class Page:
    number: int | None  # None where the format has no fixed pages (DOCX)
    text: str


@dataclass(frozen=True)
class Passage:
    position: int
    page: int | None
    text: str


def redact(text: str) -> str:
    """Remove email addresses and phone numbers."""

    def phone(match: re.Match[str]) -> str:
        digits = sum(c.isdigit() for c in match.group())
        return "[phone]" if 10 <= digits <= 13 else match.group()

    return _DIGITS.sub(phone, _EMAIL.sub("[email]", text))


def split(pages: list[Page]) -> list[Passage]:
    """Passages never cross a page, so each can name the page it came from."""
    passages: list[Passage] = []
    for page in pages:
        text = page.text.replace("\x00", "").strip()
        start = 0
        while start < len(text):
            end = min(start + PASSAGE_CHARS, len(text))
            if end < len(text):  # break at a line, else between words, in the second half
                for separator in ("\n", " "):
                    found = text.rfind(separator, start + PASSAGE_CHARS // 2, end)
                    if found > 0:
                        end = found
                        break
            passages.append(Passage(len(passages), page.number, text[start:end].strip()))
            if end >= len(text):
                break
            start = end - OVERLAP_CHARS
            space = text.find(" ", start, end)
            start = space + 1 if space >= 0 else start
    return passages
