"""Tests for the PDF to Markdown converter."""

from __future__ import annotations

from pathlib import Path

import pytest
from convert.converters import convert_pdf, convert_pdfs, find_pdfs
from convert.converters.pdf_markdown import _join
from convert.shell.errors import ConvertError
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

# -- one document -----------------------------------------------------------------------------


def test_headings_follow_font_size(build_report):
    document = convert_pdf(build_report(sections=1))

    lines = document.text.splitlines()
    assert "# Credential Verification" in lines
    assert "## Section 1" in lines
    assert "### Details 1" in lines
    assert document.pages == 1


def test_wrapped_lines_become_one_paragraph(build_report):
    text = convert_pdf(build_report(sections=1)).text

    paragraphs = [block for block in text.split("\n\n") if block.startswith("Privacy preserving")]
    assert len(paragraphs) == 2
    assert all("\n" not in paragraph.strip() for paragraph in paragraphs)


def test_lists_become_markdown_items(build_report):
    lines = convert_pdf(build_report(sections=1)).text.splitlines()

    assert "- Bullet one of section 1" in lines
    assert "1. Step 1" in lines
    assert "2. Step 2" in lines
    assert not any("(cid:" in line for line in lines)


def test_table_becomes_gfm_table(build_report):
    text = convert_pdf(build_report(sections=1)).text

    assert "| Name | Score |\n| --- | --- |\n| Alice | 90 |\n| Bob \\| Jr | 85 |" in text
    assert text.count("Alice") == 1  # the table text is not repeated as a paragraph


def test_running_header_and_page_numbers_are_removed(build_report):
    text = convert_pdf(build_report(sections=3)).text

    assert "ACME Corp" not in text
    assert "Page 1" not in text
    assert text.count("## Section") == 3


def test_short_documents_keep_their_header(build_report):
    # With one or two pages a repeated line cannot be told apart from real content.
    assert "ACME Corp - Confidential" in convert_pdf(build_report(sections=2)).text


def test_blocks_keep_page_order(build_report):
    text = convert_pdf(build_report(sections=3)).text

    positions = [text.index(f"## Section {n}") for n in (1, 2, 3)]
    assert positions == sorted(positions)


def test_pdf_without_text_is_reported(build_blank):
    with pytest.raises(ConvertError, match="no extractable text"):
        convert_pdf(build_blank())


def test_password_protected_pdf_is_reported(build_protected):
    with pytest.raises(ConvertError, match="password"):
        convert_pdf(build_protected())


def test_corrupt_file_is_reported(tmp_path: Path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf")

    with pytest.raises(ConvertError, match="Cannot read 'broken.pdf'"):
        convert_pdf(broken)


def test_unicode_bullets_and_bold_lines(tmp_path: Path):
    path = tmp_path / "plain.pdf"
    canvas = Canvas(str(path), pagesize=A4)
    canvas.setFont("Helvetica", 11)
    canvas.drawString(72, 750, "Intro text.")
    canvas.drawString(72, 700, "\u2022 first")
    canvas.drawString(72, 685, "\u2022 second")
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(72, 640, "Only bold line")
    canvas.save()

    lines = convert_pdf(path).text.splitlines()

    assert lines[0] == "Intro text."
    assert "- first" in lines
    assert "- second" in lines
    assert "**Only bold line**" in lines


def test_join_glues_hyphenated_words_only_before_lowercase():
    assert _join(["inter-", "national"]) == "international"
    assert _join(["see Fig-", "ure 3"]) == "see Figure 3"
    assert _join(["COVID-", "19 cases"]) == "COVID- 19 cases"
    assert _join(["one", "two"]) == "one two"


# -- finding inputs ---------------------------------------------------------------------------


def test_find_pdfs_accepts_files_folders_and_patterns(build_report, tmp_path: Path):
    a = build_report("a.pdf", sections=1)
    b = build_report("b.PDF", sections=1)
    nested = build_report("c.pdf", sections=1, directory=tmp_path / "sub")
    (tmp_path / "notes.txt").write_text("not a pdf")

    assert find_pdfs([tmp_path]) == sorted([a.resolve(), b.resolve()])
    assert find_pdfs([tmp_path], recursive=True) == sorted([a.resolve(), b.resolve(), nested.resolve()])
    assert find_pdfs([str(tmp_path / "*.pdf")]) == [a.resolve()]  # patterns follow the OS case rules
    assert find_pdfs([a, a, str(tmp_path / "a.pdf")]) == [a.resolve()]


@pytest.mark.parametrize("pattern", ["nope.pdf", "*.nothing"])
def test_find_pdfs_rejects_missing_input(tmp_path: Path, pattern: str):
    with pytest.raises(ConvertError):
        find_pdfs([str(tmp_path / pattern)])


def test_find_pdfs_rejects_folder_without_pdfs(tmp_path: Path):
    with pytest.raises(ConvertError, match="--recursive"):
        find_pdfs([tmp_path])


# -- batch ------------------------------------------------------------------------------------


def test_batch_writes_one_markdown_file_per_pdf(build_report, tmp_path: Path):
    sources = [build_report("one.pdf", sections=1), build_report("two.pdf", sections=2)]
    seen = []

    results = convert_pdfs(sources, tmp_path / "out", progress=seen.append)

    assert [r.status for r in results] == ["converted", "converted"]
    assert seen == results
    assert "# Credential Verification" in (tmp_path / "out" / "one.md").read_text(encoding="utf-8")
    assert results[1].pages == 2


def test_batch_continues_after_a_failure(build_report, build_blank, tmp_path: Path):
    sources = [build_blank("scan.pdf"), build_report("ok.pdf", sections=1)]

    results = convert_pdfs(sources, tmp_path / "out")

    assert [r.status for r in results] == ["failed", "converted"]
    assert "no extractable text" in results[0].message
    assert not (tmp_path / "out" / "scan.md").exists()


def test_batch_skips_existing_unless_forced(build_report, tmp_path: Path):
    source = build_report("doc.pdf", sections=1)
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.md").write_text("old", encoding="utf-8")

    skipped = convert_pdfs([source], out)[0]
    assert skipped.status == "skipped"
    assert "--force" in skipped.message
    assert (out / "doc.md").read_text(encoding="utf-8") == "old"

    assert convert_pdfs([source], out, overwrite=True)[0].status == "converted"
    assert (out / "doc.md").read_text(encoding="utf-8") != "old"


def test_same_file_name_from_two_folders_does_not_overwrite(build_report, tmp_path: Path):
    first = build_report("report.pdf", sections=1, directory=tmp_path / "a")
    second = build_report("report.pdf", sections=2, directory=tmp_path / "b")

    results = convert_pdfs([first, second], tmp_path / "out")

    assert [r.target.name for r in results] == ["report.md", "report-2.md"]
    assert all(r.status == "converted" for r in results)


def test_unwritable_output_is_a_failure_not_a_crash(build_report, tmp_path: Path):
    source = build_report("doc.pdf", sections=1)
    blocker = tmp_path / "file"
    blocker.write_text("a file where a folder is needed")

    result = convert_pdfs([source], blocker / "out")[0]

    assert result.status == "failed"
    assert "Cannot write" in result.message
