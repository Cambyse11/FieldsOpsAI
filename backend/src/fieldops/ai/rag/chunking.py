"""Structure-aware chunking.

Splits on headings first (Markdown `#` headings, numbered PDF headings such as `4.2 Reset`),
then packs paragraphs into chunks of at most `max_words`, with a word overlap between
consecutive chunks of the same section. Every chunk keeps its page and section path so a
citation can point to it. Word counts approximate tokens (~1.3 tokens per English word).
"""

import re
from dataclasses import dataclass
from typing import Final

from fieldops.ai.rag.parsing import ParsedDocument

DEFAULT_MAX_WORDS: Final = 350  # ≈ 450-500 tokens
DEFAULT_OVERLAP_WORDS: Final = 50

_MD_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z][^.!?]{2,78})$")


@dataclass(frozen=True, slots=True)
class Chunk:
    index: int
    page_number: int | None
    section: str
    content: str


@dataclass(slots=True)
class _Section:
    page: int | None
    path: str
    paragraphs: list[str]


def _heading(line: str) -> tuple[int, str] | None:
    if match := _MD_HEADING.match(line):
        return len(match.group(1)), match.group(2).strip()
    if match := _NUMBERED_HEADING.match(line.strip()):
        return match.group(1).count(".") + 1, f"{match.group(1)} {match.group(2).strip()}"
    return None


def _sections(document: ParsedDocument) -> list[_Section]:
    sections: list[_Section] = []
    trail: list[tuple[int, str]] = []  # heading stack: (level, title)
    for page in document.pages:
        current = _Section(page.number, " > ".join(t for _, t in trail), [])
        sections.append(current)
        paragraph: list[str] = []
        for raw in [*page.text.split("\n"), ""]:  # trailing "" flushes the last paragraph
            line = raw.strip()
            heading = _heading(line)
            if (heading or not line) and paragraph:
                current.paragraphs.append(" ".join(paragraph))
                paragraph = []
            if heading:
                level, title = heading
                trail = [(lvl, t) for lvl, t in trail if lvl < level] + [(level, title)]
                current = _Section(page.number, " > ".join(t for _, t in trail), [])
                sections.append(current)
            elif line:
                paragraph.append(line)
    return [s for s in sections if s.paragraphs]


def _windows(words: list[str], max_words: int, overlap: int) -> list[list[str]]:
    step = max_words - overlap
    return [words[i : i + max_words] for i in range(0, max(len(words) - overlap, 1), step)]


def chunk_document(
    document: ParsedDocument,
    *,
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[Chunk]:
    if not 0 <= overlap_words < max_words:
        raise ValueError("overlap_words must be in [0, max_words).")
    chunks: list[Chunk] = []

    def emit(section: _Section, text: str) -> None:
        chunks.append(Chunk(len(chunks), section.page, section.path, text))

    for section in _sections(document):
        buffer: list[str] = []  # paragraphs of the chunk being built
        size = 0
        for paragraph in section.paragraphs:
            words = paragraph.split()
            if len(words) > max_words:  # oversized paragraph: flush, then hard-split it
                if buffer:
                    emit(section, "\n\n".join(buffer))
                    buffer, size = [], 0
                for window in _windows(words, max_words, overlap_words):
                    emit(section, " ".join(window))
                continue
            if size + len(words) > max_words and buffer:
                emit(section, "\n\n".join(buffer))
                tail = " ".join(buffer).split()[-overlap_words:] if overlap_words else []
                buffer, size = ([" ".join(tail)], len(tail)) if tail else ([], 0)
            buffer.append(paragraph)
            size += len(words)
        if buffer:
            emit(section, "\n\n".join(buffer))
    return chunks
