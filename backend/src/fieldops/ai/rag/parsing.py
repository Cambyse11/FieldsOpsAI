"""Upload validation and text extraction.

Uploads are untrusted: the extension must be on an allowlist, the content must match the
claimed type (magic bytes / strict UTF-8), and size and page counts are bounded. Nothing
from the file is ever executed or rendered.
"""

import io
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Final

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_PDF_PAGES: Final = 300
_PDF_MAGIC: Final = b"%PDF-"


class DocumentFormat(StrEnum):
    PDF = "application/pdf"
    MARKDOWN = "text/markdown"
    TEXT = "text/plain"


_EXTENSIONS: Final[dict[str, DocumentFormat]] = {
    ".pdf": DocumentFormat.PDF,
    ".md": DocumentFormat.MARKDOWN,
    ".markdown": DocumentFormat.MARKDOWN,
    ".txt": DocumentFormat.TEXT,
}


class InvalidUploadError(ValueError):
    """The file is refused before any processing. Messages are safe to show to the user."""


@dataclass(frozen=True, slots=True)
class ParsedPage:
    number: int | None  # 1-based PDF page; None for text formats
    text: str


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    format: DocumentFormat
    pages: tuple[ParsedPage, ...]


def safe_filename(filename: str) -> str:
    """Base name only (no directory parts from either path flavour), bounded length."""
    name = PureWindowsPath(PurePosixPath(filename).name).name.strip()
    if not name or name in {".", ".."}:
        raise InvalidUploadError("The file has no usable name.")
    return name[:200]


def detect_format(filename: str, content: bytes, max_bytes: int) -> DocumentFormat:
    if not content:
        raise InvalidUploadError("The file is empty.")
    if len(content) > max_bytes:
        raise InvalidUploadError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")
    suffix = PurePosixPath(filename.lower()).suffix
    fmt = _EXTENSIONS.get(suffix)
    if fmt is None:
        allowed = ", ".join(sorted(_EXTENSIONS))
        raise InvalidUploadError(f"Unsupported file type. Allowed: {allowed}.")
    if fmt is DocumentFormat.PDF:
        if not content.startswith(_PDF_MAGIC):
            raise InvalidUploadError("The file content is not a PDF.")
    elif b"\x00" in content:
        raise InvalidUploadError("Text files must not contain binary data.")
    return fmt


def _normalise(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip()


def _parse_pdf(content: bytes) -> tuple[ParsedPage, ...]:
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise InvalidUploadError("Encrypted PDFs are not supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise InvalidUploadError(f"PDFs are limited to {MAX_PDF_PAGES} pages.")
        pages = tuple(
            ParsedPage(number=i, text=_normalise(page.extract_text() or ""))
            for i, page in enumerate(reader.pages, start=1)
        )
    except PdfReadError as exc:
        raise InvalidUploadError("The PDF could not be read.") from exc
    return pages


def parse_document(filename: str, content: bytes, *, max_bytes: int) -> ParsedDocument:
    fmt = detect_format(filename, content, max_bytes)
    if fmt is DocumentFormat.PDF:
        pages = _parse_pdf(content)
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InvalidUploadError("Text files must be UTF-8 encoded.") from exc
        pages = (ParsedPage(number=None, text=_normalise(text)),)
    if not any(page.text for page in pages):
        raise InvalidUploadError("No extractable text (scanned PDFs need OCR, not supported).")
    return ParsedDocument(format=fmt, pages=pages)
