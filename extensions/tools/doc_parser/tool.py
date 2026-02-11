"""
Document Parser Tool — Parse PDF, DOCX, Markdown, and TXT files.

Implements: docs/specs/operations.md §14
"""

import logging
from pathlib import Path
from typing import Optional, Callable

from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool

logger = logging.getLogger(__name__)


class DocParserTool(ITool):
    """
    Parses documents into structured text. Supports PDF, DOCX, MD, TXT.
    """

    def __init__(self):
        self._config: dict = {}

    @property
    def name(self) -> str:
        return "doc_parser"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return (
            "Parse a document file and extract its text content. "
            "Supports PDF, DOCX, Markdown, and plain text files. "
            "Returns structured text with page/section metadata. "
            "Use when the user provides a file path or URL to a document."
        )

    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the document file",
                },
                "format": {
                    "type": "string",
                    "enum": ["pdf", "docx", "md", "txt", "auto"],
                    "description": "Document format. 'auto' detects from extension.",
                    "default": "auto",
                },
                "pages": {
                    "type": "string",
                    "description": "Page range for PDF, e.g. '1-5' or '1,3,5'. Default: all.",
                    "default": "all",
                },
                "chunk": {
                    "type": "boolean",
                    "description": "Whether to chunk the output for vector storage.",
                    "default": False,
                },
            },
            "required": ["file_path"],
        }

    @property
    def returns(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Extracted text content"},
                "pages": {"type": "integer", "description": "Total pages (PDF only)"},
                "format": {"type": "string", "description": "Detected format"},
                "chunks": {
                    "type": "array",
                    "description": "Chunked text (only if chunk=true)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "metadata": {"type": "object"},
                        },
                    },
                },
            },
        }

    # --- Parser dispatch ---

    def _get_parser(self, fmt: str) -> Optional[Callable]:
        """Return a parser function for the given format."""
        parsers = {
            "pdf": self._parse_pdf,
            "docx": self._parse_docx,
            "md": self._parse_md,
            "txt": self._parse_txt,
        }
        return parsers.get(fmt)

    async def _parse_pdf(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Extract text from PDF using pypdf."""
        from pypdf import PdfReader

        reader = PdfReader(str(file_path))
        pages_param = params.get("pages", "all")
        if pages_param == "all":
            page_indices = range(len(reader.pages))
        else:
            page_indices = self._parse_page_range(pages_param, len(reader.pages))
        text = "\n\n".join(reader.pages[i].extract_text() or "" for i in page_indices)
        return text, {"pages": len(reader.pages)}

    async def _parse_docx(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Extract text from DOCX using python-docx."""
        from docx import Document

        doc = Document(str(file_path))
        text = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return text, {"paragraphs": len(doc.paragraphs)}

    async def _parse_md(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Read Markdown file as-is."""
        text = file_path.read_text(encoding="utf-8")
        return text, {"format": "md"}

    async def _parse_txt(self, file_path: Path, params: dict) -> tuple[str, dict]:
        """Read plain text file."""
        text = file_path.read_text(encoding="utf-8")
        return text, {"format": "txt"}

    @staticmethod
    def _parse_page_range(spec: str, total: int) -> list[int]:
        """Parse '1-5' or '1,3,5' into list of 0-based page indices."""
        indices = []
        for part in spec.split(","):
            part = part.strip()
            if "-" in part:
                start, end = part.split("-", 1)
                indices.extend(range(int(start) - 1, min(int(end), total)))
            else:
                idx = int(part) - 1
                if 0 <= idx < total:
                    indices.append(idx)
        return indices

    # --- Chunking ---

    def _chunk_text(self, text: str, metadata: dict) -> list[dict]:
        """Split text into chunks for vector storage."""
        chunk_size = self._config.get("chunking", {}).get("chunk_size", 512)
        overlap = self._config.get("chunking", {}).get("chunk_overlap", 50)

        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk_text = text[start:end]
            chunks.append({
                "text": chunk_text,
                "metadata": {**metadata, "chunk_index": len(chunks)},
            })
            start = end - overlap
        return chunks

    # --- Lifecycle ---

    async def initialize(self, config: dict) -> None:
        """Store config for chunking parameters."""
        self._config = config

    async def execute(self, context: Context, params: dict) -> Result:
        """Parse document and return text content."""
        file_path = Path(params["file_path"])
        if not file_path.exists():
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"File not found: {file_path}",
                error_type="FileNotFoundError",
            )

        fmt = params.get("format", "auto")
        if fmt == "auto":
            fmt = file_path.suffix.lstrip(".").lower()

        parser = self._get_parser(fmt)
        if not parser:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Unsupported format: {fmt}",
                error_type="UnsupportedFormatError",
            )

        try:
            text, metadata = await parser(file_path, params)
        except Exception as e:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message=f"Parse error: {e}",
                error_type=type(e).__name__,
            )

        result_data = {"text": text, "format": fmt, **metadata}

        if params.get("chunk", False):
            result_data["chunks"] = self._chunk_text(text, metadata)

        return Result(status=ResultStatus.SUCCESS, data=result_data)

    async def cleanup(self) -> None:
        pass

    async def health_check(self) -> bool:
        return True
