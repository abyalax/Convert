"""Convert PDF documents to Markdown.

The conversion is layout based, not semantic. PDFs carry no notion of "heading" or
"list", so the structure is rebuilt from what is drawn on the page:

* the most common font size is the body text, larger sizes become headings
  (the biggest size is ``#``, the next ``##`` and so on, up to six levels);
* lines that start with a bullet or a number become list items;
* ruled tables become GitHub-flavoured Markdown tables;
* lines that repeat near the top or bottom edge of most pages (running headers,
  page numbers) are dropped;
* consecutive lines are joined into one paragraph and words broken with a hyphen
  at the end of a line are glued back together.

Scanned PDFs hold pictures instead of text and are reported as an error: OCR is not
part of this module. Text laid out in several columns is read straight across the page.
"""

from __future__ import annotations

import glob
import math
import re
import statistics
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Literal

import pdfplumber

from convert.shell.errors import ConvertError

MARKDOWN_SUFFIX = ".md"

_MAX_HEADING_LEVEL = 6
_MAX_HEADING_CHARS = 150
#: A line is a heading candidate when its font is at least this much larger than the body.
_HEADING_RATIO = 1.1
#: Share of a page (from the top and from the bottom) searched for running headers/footers.
_EDGE_FRACTION = 0.08
#: Running headers/footers are only looked for in documents with at least this many pages.
_MIN_PAGES_FOR_RUNNING = 3

_BOLD_FONT = re.compile(r"bold|black|heavy|demi", re.IGNORECASE)
# U+F0B7 and U+F0A7 are the bullets Word writes with the Symbol and Wingdings fonts. A bullet
# drawn with a font that has no unicode map comes out as "(cid:127)"; at the start of a line
# that is almost always a list marker.
_BULLET = re.compile(r"^(?:[•●▪◦‣∙·*\-–\uf0b7\uf0a7]|\(cid:\d+\))\s+(?P<text>\S.*)$")
_NUMBERED = re.compile(r"^(?P<number>\d{1,3})[.)]\s+(?P<text>\S.*)$")
_DIGITS = re.compile(r"\d+")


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


@dataclass(frozen=True)
class _Line:
    text: str
    size: float
    bold: bool
    top: float
    bottom: float


@dataclass
class _Block:
    kind: Literal["heading", "paragraph", "item", "table"]
    top: float
    level: int = 0
    lines: list[_Line] = field(default_factory=list)
    table: str = ""


@dataclass(frozen=True)
class _Page:
    height: float
    lines: list[_Line]
    tables: list[tuple[float, str]]  # (top, markdown)


# -- finding input files ----------------------------------------------------------------------


def find_pdfs(inputs: Iterable[str | Path], *, recursive: bool = False) -> list[Path]:
    """Expand files, folders and glob patterns into a de-duplicated list of PDF paths.

    A folder contributes the ``.pdf`` files directly inside it (all levels with
    ``recursive``). Patterns such as ``data/raw/*.pdf`` are expanded here so they also
    work in shells that do not do it, like PowerShell and cmd.

    Raises:
        ConvertError: if an input does not exist, matches nothing, or no PDF is found.
    """
    found: dict[Path, None] = {}  # a dict keeps first-seen order
    for entry in inputs:
        text = str(entry)
        path = Path(text).expanduser()
        if glob.has_magic(text):
            matches = [Path(m) for m in sorted(glob.glob(str(path), recursive=True))]
            pdfs = [m for m in matches if m.is_file() and _is_pdf_name(m)]
            if not pdfs:
                raise ConvertError(f"No PDF files match '{text}'.")
        elif path.is_dir():
            walker = path.rglob("*") if recursive else path.glob("*")
            pdfs = sorted(p for p in walker if p.is_file() and _is_pdf_name(p))
            if not pdfs:
                hint = "" if recursive else " Use --recursive to search sub folders."
                raise ConvertError(f"No PDF files found in '{text}'.{hint}")
        elif path.is_file():
            pdfs = [path]
        else:
            raise ConvertError(f"'{text}' does not exist.")
        for pdf in pdfs:
            found.setdefault(pdf.resolve(), None)
    return list(found)


def _is_pdf_name(path: Path) -> bool:
    return path.suffix.lower() == ".pdf"


# -- batch conversion -------------------------------------------------------------------------


def convert_pdfs(
    sources: Sequence[Path],
    output_dir: str | Path,
    *,
    overwrite: bool = False,
    progress: Callable[[ConversionResult], None] | None = None,
) -> list[ConversionResult]:
    """Convert every PDF in ``sources`` to ``<output_dir>/<name>.md``.

    One broken file never stops the batch: its failure is recorded in the result and
    the next file is converted. Existing targets are skipped unless ``overwrite``.
    Two sources with the same file name get distinct targets (``name.md``, ``name-2.md``).

    ``progress`` is called with each result as soon as it is known.
    """
    directory = Path(output_dir)
    results: list[ConversionResult] = []
    for source, target in zip(sources, _plan_targets(sources, directory), strict=True):
        result = _convert_one(source, target, overwrite=overwrite)
        results.append(result)
        if progress is not None:
            progress(result)
    return results


def _plan_targets(sources: Sequence[Path], directory: Path) -> list[Path]:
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


def _convert_one(source: Path, target: Path, *, overwrite: bool) -> ConversionResult:
    if target.exists() and not overwrite:
        return ConversionResult(
            source,
            "skipped",
            target,
            message=f"Skipped '{source.name}': {target} already exists (use --force to overwrite).",
        )
    try:
        document = convert_pdf(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(document.text, encoding="utf-8")
    except ConvertError as error:
        return ConversionResult(source, "failed", message=str(error))
    except OSError as error:
        return ConversionResult(source, "failed", message=f"Cannot write '{target}': {error.strerror or error}")
    return ConversionResult(source, "converted", target, pages=document.pages)


# -- one PDF ----------------------------------------------------------------------------------


def convert_pdf(path: str | Path) -> MarkdownDocument:
    """Read one PDF and return its content as Markdown.

    Raises:
        ConvertError: if the file cannot be read, is protected, or holds no text.
    """
    path = Path(path)
    try:
        with pdfplumber.open(path) as pdf:
            pages = [_read_page(page) for page in pdf.pages]
    except ConvertError:
        raise
    except Exception as error:  # pdfminer raises many unrelated types for damaged files
        raise ConvertError(f"Cannot read '{path.name}': {_explain(error)}") from error

    text = _render(pages)
    if not text:
        raise ConvertError(f"'{path.name}' has no extractable text (scanned PDF? OCR is not supported).")
    return MarkdownDocument(text, len(pages))


def _explain(error: Exception) -> str:
    # pdfplumber wraps the original pdfminer error as the first argument of its own.
    inner = error.args[0] if error.args and isinstance(error.args[0], Exception) else error
    name = type(inner).__name__
    if "password" in name.lower() or "encrypt" in name.lower():
        return "the PDF is password protected."
    detail = str(inner)
    return f"not a valid PDF ({name}: {detail})." if detail else f"not a valid PDF ({name})."


def _read_page(page: pdfplumber.page.Page) -> _Page:
    tables: list[tuple[float, str]] = []
    boxes: list[tuple[float, float, float, float]] = []
    for table in page.find_tables():
        rows = table.extract()
        row_lengths = [len(row) for row in rows]
        if len(rows) >= 2 and row_lengths and max(row_lengths) >= 2:  # a lone box is not a table
            markdown = _table_markdown(rows)
            if markdown:  # only add if table has valid content
                tables.append((table.bbox[1], markdown))
                boxes.append(table.bbox)

    def outside_tables(obj: dict) -> bool:
        if obj.get("object_type") != "char":
            return True
        x = (obj["x0"] + obj["x1"]) / 2
        y = (obj["top"] + obj["bottom"]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for x0, top, x1, bottom in boxes)

    source = page.filter(outside_tables) if boxes else page
    lines = [
        line
        for raw in source.extract_text_lines(strip=True, return_chars=True)
        if (line := _make_line(raw)) is not None
    ]
    # Without this every page stays in memory until the file is closed: pdfplumber caches
    # the characters of each page in get_textmap, which flush_cache() does not clear.
    # On a 190 page document this is the difference between 900 MB and 45 MB.
    source.get_textmap.cache_clear()
    page.flush_cache()
    return _Page(float(page.height), lines, tables)


def _make_line(raw: dict) -> _Line | None:
    chars = [c for c in raw["chars"] if c["text"].strip()]
    text = raw["text"].strip()
    if not chars or not text:
        return None
    size = Counter(round(c["size"] * 2) / 2 for c in chars).most_common(1)[0][0]
    bold_share = sum(bool(_BOLD_FONT.search(c["fontname"])) for c in chars) / len(chars)
    return _Line(text, size, bold_share >= 0.8, raw["top"], raw["bottom"])


def _table_markdown(rows: list[list[str | None]]) -> str:
    cleaned = [[_cell(cell) for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    if not cleaned:
        return ""
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    header, *body = cleaned
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * width]
    lines.extend("| " + " | ".join(row) + " |" for row in body)
    return "\n".join(lines)


def _cell(value: str | None) -> str:
    return " ".join((value or "").split()).replace("|", "\\|")


# -- document level analysis ------------------------------------------------------------------


def _render(pages: list[_Page]) -> str:
    _drop_running_lines(pages)
    lines = [line for page in pages for line in page.lines]
    if not lines and not any(page.tables for page in pages):
        return ""

    body = _body_size(lines)
    levels = _heading_levels(lines, body)
    gap_limit = _paragraph_gap(pages, body)

    blocks: list[_Block] = []
    for page in pages:
        blocks.extend(_page_blocks(page, levels, gap_limit))
    return _assemble(blocks)


def _body_size(lines: list[_Line]) -> float:
    weight: Counter[float] = Counter()
    for line in lines:
        weight[line.size] += len(line.text)
    return weight.most_common(1)[0][0] if weight else 0.0


def _heading_levels(lines: list[_Line], body: float) -> dict[float, int]:
    """Map each font size clearly larger than the body to a heading level."""
    sizes = {
        line.size
        for line in lines
        if body and line.size >= body * _HEADING_RATIO and len(line.text) <= _MAX_HEADING_CHARS
    }
    ranked = sorted(sizes, reverse=True)[:_MAX_HEADING_LEVEL]
    return {size: level for level, size in enumerate(ranked, start=1)}


def _paragraph_gap(pages: list[_Page], body: float) -> float:
    """Vertical gap between lines above which a new paragraph starts.

    Line spacing differs per document (single, 1.5, double), so the gap is measured
    from the document itself: the lower quartile of all gaps is the normal line gap.
    """
    gaps = [
        after.top - before.bottom
        for page in pages
        for before, after in pairwise(page.lines)
        if after.top >= before.bottom
    ]
    normal = 0.0
    if len(gaps) >= 2:
        normal = statistics.quantiles(gaps, n=4)[0]
    elif gaps:
        normal = gaps[0]
    return max(0.4 * body, 1.5 * normal)


def _drop_running_lines(pages: list[_Page]) -> None:
    """Remove headers, footers and page numbers repeated on at least half of the pages."""
    if len(pages) < _MIN_PAGES_FOR_RUNNING:
        return

    def at_edge(page: _Page, line: _Line) -> bool:
        return line.bottom <= page.height * _EDGE_FRACTION or line.top >= page.height * (1 - _EDGE_FRACTION)

    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({_normalize(line.text) for line in page.lines if at_edge(page, line)})
    needed = math.ceil(len(pages) / 2)
    running = {key for key, count in counts.items() if count >= needed}
    if not running:
        return
    for page in pages:
        page.lines[:] = [line for line in page.lines if not (at_edge(page, line) and _normalize(line.text) in running)]


def _normalize(text: str) -> str:
    """Make "Page 3" and "Page 4" compare equal."""
    return _DIGITS.sub("#", text.strip().lower())


# -- building blocks --------------------------------------------------------------------------


def _page_blocks(page: _Page, levels: dict[float, int], gap_limit: float) -> list[_Block]:
    blocks: list[_Block] = []
    for line in page.lines:
        kind, level = _classify(line, levels)
        previous = blocks[-1] if blocks else None
        if previous is not None and _continues(previous, line, kind, level, gap_limit):
            previous.lines.append(line)
        else:
            blocks.append(_Block(kind, line.top, level, [line]))
    blocks.extend(_Block("table", top, table=markdown) for top, markdown in page.tables)
    blocks.sort(key=lambda block: block.top)
    return blocks


def _classify(line: _Line, levels: dict[float, int]) -> tuple[Literal["heading", "paragraph", "item"], int]:
    level = levels.get(line.size, 0)
    if level and len(line.text) <= _MAX_HEADING_CHARS:
        return "heading", level
    if _BULLET.match(line.text) or _NUMBERED.match(line.text):
        return "item", 0
    return "paragraph", 0


def _continues(previous: _Block, line: _Line, kind: str, level: int, gap_limit: float) -> bool:
    if kind == "item" or previous.kind == "table":
        return False
    last = previous.lines[-1]
    if line.top - last.bottom > gap_limit:
        return False
    if kind == "heading":
        return previous.kind == "heading" and previous.level == level
    return previous.kind in ("paragraph", "item") and line.bold == last.bold


def _assemble(blocks: list[_Block]) -> str:
    """Join rendered blocks; items of the same list are on consecutive lines."""
    parts: list[str] = []
    previous: tuple[str, str] | None = None  # (kind, text) of the last block
    for block in blocks:
        text = _render_block(block)
        if parts and previous is not None:
            same_list = previous[0] == block.kind == "item" and previous[1].startswith("- ") == text.startswith("- ")
            parts.append("\n" if same_list else "\n\n")
        parts.append(text)
        previous = (block.kind, text)
    return "".join(parts) + "\n"


def _render_block(block: _Block) -> str:
    if block.kind == "table":
        return block.table
    text = _join([line.text for line in block.lines])
    if block.kind == "heading":
        return f"{'#' * block.level} {text}"
    if block.kind == "item":
        return _render_item(text)
    if all(line.bold for line in block.lines):
        return f"**{text}**"
    return f"\\{text}" if text[0] in "#>" else text


def _render_item(text: str) -> str:
    if match := _BULLET.match(text):
        return f"- {match['text']}"
    match = _NUMBERED.match(text)
    assert match is not None  # _classify only produces items that match
    return f"{match['number']}. {match['text']}"


def _join(lines: list[str]) -> str:
    """Join wrapped lines, gluing back words that were hyphenated at the line end."""
    text = lines[0]
    for line in lines[1:]:
        if len(text) > 1 and text.endswith("-") and text[-2].isalpha() and line[:1].islower():
            text = text[:-1] + line
        else:
            text = f"{text} {line}"
    return text
