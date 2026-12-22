"""Fixtures that build small, realistic PDF files with reportlab."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

LOREM = (
    "Privacy preserving verification lets a verifier check a claim without learning "
    "anything beyond the fact that the claim is true. Interoperability between "
    "institutions depends on shared formats and on trustworthy issuers. "
)

type PdfBuilder = Callable[..., Path]


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    return {
        "body": ParagraphStyle("body", parent=base, fontName="Helvetica", fontSize=11, leading=14),
        "title": ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=24, leading=30),
        "h1": ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=16, leading=20),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=13, leading=17),
    }


def _decorate(canvas: Canvas, doc: SimpleDocTemplate) -> None:
    """Running header and page number, as found in most real documents."""
    width, height = A4
    canvas.saveState()
    canvas.setFont("Helvetica", 9)
    canvas.drawString(2 * cm, height - 1.2 * cm, "ACME Corp - Confidential")
    canvas.drawRightString(width - 2 * cm, 1.0 * cm, f"Page {doc.page}")
    canvas.restoreState()


@pytest.fixture
def build_report(tmp_path: Path) -> PdfBuilder:
    """Return ``build(name="report.pdf", sections=3)`` that writes a multi-page report."""

    def build(name: str = "report.pdf", *, sections: int = 3, directory: Path | None = None) -> Path:
        path = (directory or tmp_path) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        s = _styles()
        story: list = [Paragraph("Credential Verification", s["title"]), Spacer(1, 12)]
        for number in range(1, sections + 1):
            story.append(Paragraph(f"Section {number}", s["h1"]))
            story.append(Spacer(1, 6))
            story.append(Paragraph(LOREM * 4, s["body"]))
            story.append(Spacer(1, 10))
            story.append(Paragraph(f"Details {number}", s["h2"]))
            story.append(Spacer(1, 4))
            story.append(Paragraph(LOREM * 2, s["body"]))
            story.append(Spacer(1, 10))
            story.append(
                ListFlowable(
                    [ListItem(Paragraph(f"Bullet one of section {number}", s["body"])) for _ in range(1)]
                    + [ListItem(Paragraph("Bullet two " + LOREM, s["body"]))],
                    bulletType="bullet",
                    start="•",
                )
            )
            story.append(Spacer(1, 10))
            story.append(
                ListFlowable(
                    [ListItem(Paragraph(f"Step {i}", s["body"])) for i in (1, 2)], bulletType="1", bulletFormat="%s."
                )
            )
            story.append(Spacer(1, 10))
            table = Table(
                [["Name", "Score"], ["Alice", "90"], ["Bob | Jr", "85"]],
                style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]),
            )
            story.append(table)
            story.append(Spacer(1, 14))
            if number < sections:
                story.append(PageBreak())
        SimpleDocTemplate(str(path), pagesize=A4).build(story, onFirstPage=_decorate, onLaterPages=_decorate)
        return path

    return build


@pytest.fixture
def build_blank(tmp_path: Path) -> PdfBuilder:
    """Return ``build(name)`` that writes a one page PDF without any text (like a scan)."""

    def build(name: str = "blank.pdf") -> Path:
        path = tmp_path / name
        canvas = Canvas(str(path), pagesize=A4)
        canvas.rect(100, 100, 200, 200)
        canvas.showPage()
        canvas.save()
        return path

    return build


@pytest.fixture
def build_protected(tmp_path: Path) -> PdfBuilder:
    """Return ``build(name)`` that writes a password protected PDF."""
    from reportlab.lib.pdfencrypt import StandardEncryption

    def build(name: str = "secret.pdf") -> Path:
        path = tmp_path / name
        canvas = Canvas(str(path), encrypt=StandardEncryption("user-pw", ownerPassword="owner-pw"))
        canvas.drawString(100, 700, "Top secret")
        canvas.save()
        return path

    return build
