"""Convert PDF documents to Markdown using MinerU.

MinerU is a powerful document parsing tool that uses AI to extract structured
content from PDFs, including scanned documents, academic papers, and complex layouts.
It provides better quality conversion than text-based extraction for many document types.

This module integrates MinerU into the converter framework, providing the same interface
as the pdfplumber-based converter.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from mineru.parser import parse, ParseResult

from convert.shell.errors import ConvertError

MARKDOWN_SUFFIX = ".md"


@dataclass(frozen=True)
class MarkdownDocument:
    """The result of converting one PDF."""

    text: str
    pages: int


@dataclass(frozen=True)
class ConversionResult:
    """What happened to one input file in a batch."""

    source: Path
    status: Literal["converted", "skipped", "failed"]
    target: Path | None = None
    pages: int = 0
    message: str = ""


def convert_pdf(path: str | Path, *, tier: str = "standard", ocr_mode: str = "auto") -> MarkdownDocument:
    """Read one PDF and return its content as Markdown using MinerU.

    Args:
        path: Path to the PDF file.
        tier: Quality tier for parsing. Options: "flash", "basic", "standard", "advanced".
              "flash" is fastest, "advanced" is highest quality but slowest.
        ocr_mode: OCR mode. Options: "auto", "txt", "ocr".
                  "auto" automatically chooses between text extraction and OCR.

    Returns:
        MarkdownDocument containing the converted text and page count.

    Raises:
        ConvertError: if the file cannot be read or parsed.
    """
    path = Path(path)
    try:
        result: ParseResult = parse(
            str(path),
            tier=tier,
            ocr_mode=ocr_mode,
            page_range="all",
        )
    except Exception as error:
        raise ConvertError(f"Cannot parse '{path.name}' with MinerU: {error}") from error

    if not result.markdown():
        raise ConvertError(f"'{path.name}' produced no output.")

    return MarkdownDocument(result.markdown(), len(result.pages))


def convert_pdfs(
    sources: list[Path],
    output_dir: str | Path,
    *,
    overwrite: bool = False,
    tier: str = "standard",
    ocr_mode: str = "auto",
    progress: callable[[ConversionResult], None] | None = None,
) -> list[ConversionResult]:
    """Convert every PDF in ``sources`` to ``<output_dir>/<name>.md`` using MinerU.

    Args:
        sources: List of PDF file paths to convert.
        output_dir: Directory where Markdown files will be saved.
        overwrite: If True, overwrite existing files. If False, skip them.
        tier: Quality tier for parsing.
        ocr_mode: OCR mode for parsing.
        progress: Optional callback called with each ConversionResult.

    Returns:
        List of ConversionResult objects, one per source file.
    """
    directory = Path(output_dir)
    results: list[ConversionResult] = []
    for source, target in zip(sources, _plan_targets(sources, directory), strict=True):
        result = _convert_one(source, target, overwrite=overwrite, tier=tier, ocr_mode=ocr_mode)
        results.append(result)
        if progress is not None:
            progress(result)
    return results


def _plan_targets(sources: list[Path], directory: Path) -> list[Path]:
    """Pick one unique output path per source, compared case-insensitively."""
    taken: set[str] = set()
    targets: list[Path] = []
    for source in sources:
        number = 1
        while True:
            suffix = "" if number == 1 else f"-{number}"
            name = f"{source.stem}{suffix}{MARKDOWN_SUFFIX}"
            if name.lower() not in taken:
                break
            number += 1
        taken.add(name.lower())
        targets.append(directory / name)
    return targets


def _convert_one(
    source: Path,
    target: Path,
    *,
    overwrite: bool,
    tier: str,
    ocr_mode: str,
) -> ConversionResult:
    if target.exists() and not overwrite:
        return ConversionResult(
            source,
            "skipped",
            target,
            message=f"Skipped '{source.name}': {target} already exists (use --force to overwrite).",
        )
    try:
        document = convert_pdf(source, tier=tier, ocr_mode=ocr_mode)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(document.text, encoding="utf-8")
    except ConvertError as error:
        return ConversionResult(source, "failed", message=str(error))
    except OSError as error:
        return ConversionResult(source, "failed", message=f"Cannot write '{target}': {error.strerror or error}")
    return ConversionResult(source, "converted", target, pages=document.pages)
