"""
PDF text extraction service using pypdf.

pypdf is synchronous I/O. Every call is wrapped in asyncio.to_thread()
so the FastAPI event loop is never blocked.

Text is extracted page-by-page and joined with double newlines.
Image-only pages (no extractable text) are skipped with a warning.
"""

import asyncio
import logging
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)


async def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """
    Extract plain text from a PDF given its raw bytes.

    Args:
        pdf_bytes: Raw PDF file content.

    Returns:
        Extracted text string. May be empty if the PDF is entirely image-based.

    Raises:
        PDFExtractionError: if the file cannot be parsed as a PDF.
    """

    def _extract() -> str:
        try:
            reader = PdfReader(BytesIO(pdf_bytes))
        except PdfReadError as exc:
            raise PDFExtractionError(f"Invalid or corrupt PDF: {exc}") from exc

        pages_text: list[str] = []
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if text and text.strip():
                pages_text.append(text.strip())
            else:
                logger.warning("Page %d had no extractable text (may be image-only)", i + 1)

        return "\n\n".join(pages_text)

    return await asyncio.to_thread(_extract)


class PDFExtractionError(Exception):
    """Raised when a PDF cannot be parsed or yields no text."""
