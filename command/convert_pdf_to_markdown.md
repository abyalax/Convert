### 1. Put the PDF files somewhere

Any folder works. Following the layout of this repository, keep the originals under `data/raw/`:

```
data/raw/papers/paper_a.pdf
data/raw/papers/paper_b.pdf
```

### 2. Convert one or more PDF files

From the interactive shell (`uv run convert`) or non-interactively with `-c`:

```Shell
uv run convert -c "convert pdf data/raw/papers/*.pdf"
```

The Markdown files are written to `data/processed/markdown/` (`paper_a.md`, `paper_b.md`).

**Default engine**: MinerU (AI-powered) is used by default for better quality output, including support for scanned PDFs, figures, and complex layouts.

Inputs can be mixed and repeated, and each one can be:

- a file: `convert pdf paper_a.pdf paper_b.pdf`
- a folder, which takes the `.pdf` files directly inside it: `convert pdf data/raw/papers`
- a pattern: `convert pdf "data/raw/**/*.pdf"`. Patterns are expanded by the tool itself, so they also work in PowerShell and cmd.

Quote paths that contain spaces: `convert pdf "data/raw/my papers"`.

Optional arguments:

- `-o`, `--output` : Folder for the `.md` files. Created if missing. Defaults to `data/processed/markdown`.
- `--recursive` : Also look in the sub folders of folder inputs.
- `--force` : Overwrite `.md` files that already exist. Without it an existing file is skipped with a warning, so a re-run never destroys edited output.
- `--engine` : Conversion engine. Options: `mineru` (AI-powered, default) or `pdfplumber` (fast, text-based).
- `--tier` : MinerU quality tier (only with `--engine mineru`). Options: `flash` (fastest), `basic`, `standard` (default), `advanced` (highest quality).
- `--ocr-mode` : MinerU OCR mode (only with `--engine mineru`). Options: `auto` (default), `txt` (text only), `ocr` (force OCR).

Behaviour worth knowing:

- Each PDF gives one `.md` file named after it. When two inputs share a file name (`a/report.pdf`, `b/report.pdf`) the second one is written as `report-2.md` instead of overwriting the first.
- A file that cannot be converted (damaged, password protected, scanned) is reported and the rest of the batch continues. The exit code is `1` if at least one file failed, so scripts can detect it.

### 3. How the structure is recovered

**With MinerU (default engine)**: AI-powered analysis extracts semantic structure, including headings, paragraphs, lists, tables, images, and formulas. OCR is applied automatically for scanned documents.

**With pdfplumber engine** (--engine pdfplumber): A PDF only knows where text is drawn, so the structure is rebuilt from the layout:

- **Headings**: the most common font size is the body text; larger sizes become `#`, `##`, ... in order of size (up to six levels).
- **Paragraphs**: wrapped lines are joined, and words hyphenated at the end of a line are glued back together. A new paragraph starts at a larger vertical gap than the normal line spacing of that document.
- **Lists**: lines starting with a bullet or a number (`1.` / `1)`) become `-` and `1.` items.
- **Tables**: tables drawn with ruling lines become GitHub-flavoured Markdown tables.
- **Running headers and footers**: lines repeated near the top or bottom edge of at least half of the pages (page numbers, document title) are removed. This only happens for documents of three pages or more.
- A line set completely in a bold font that is not a heading is written as `**bold**`.

### 4. Known limits

**MinerU (default)**:
- Scanned PDFs are supported via OCR
- Complex layouts, multi-column documents, and tables are handled well
- Images and figures are preserved as base64-encoded images in the Markdown
- Slower than pdfplumber, especially with higher tiers

**pdfplumber engine** (--engine pdfplumber):
- **Scanned PDFs** hold pictures, not text. They are reported as having no extractable text; OCR is not included.
- **Tables without ruling lines** (for example the booktabs style used in many papers) are not detected. Their text is kept, but the rows run together as a paragraph.
- **Several columns** are read straight across the page, so the text of neighbouring columns is mixed.
- **Inline formatting** (bold or italic words inside a sentence), links, images and formulas are not kept.
- **Heading levels depend on font size.** A heading set in the body font size (only bold) is written as `**bold**` instead of `###`.
- **Paragraphs without a visual gap** (no extra spacing and no way to tell from the layout) are merged into one.
- **Password protected PDFs** are not supported.
