"""``convert``: turn documents into other formats."""

from __future__ import annotations

import argparse
from pathlib import Path

from convert.converters import ConversionResult, convert_pdfs, find_pdfs
from convert.converters.mineru_pdf_markdown import convert_pdfs as mineru_convert_pdfs
from convert.shell import ui
from convert.shell.errors import ConvertError
from convert.shell.registry import Registry, ShellParser

DEFAULT_OUTPUT_DIR = Path("data") / "processed" / "markdown"


def register(registry: Registry) -> None:
    group = registry.group("convert", "Convert documents to other formats")

    def configure_pdf(p: ShellParser) -> None:
        p.add_argument(
            "inputs",
            nargs="+",
            completion="path",
            help="PDF files, folders with PDFs, or patterns such as data/raw/*.pdf.",
        )
        p.add_argument(
            "-o",
            "--output",
            type=Path,
            default=DEFAULT_OUTPUT_DIR,
            completion="dir",
            help=f"Folder for the .md files (created if missing). Default: {DEFAULT_OUTPUT_DIR}",
        )
        p.add_argument("--recursive", action="store_true", help="Also look in the sub folders of folder inputs.")
        p.add_argument("--force", action="store_true", help="Overwrite .md files that already exist.")
        p.add_argument(
            "--engine",
            choices=["mineru", "pdfplumber"],
            default="mineru",
            help="Conversion engine: mineru (AI-powered, default) or pdfplumber (fast, text-based).",
        )
        p.add_argument(
            "--tier",
            choices=["flash", "basic", "standard", "advanced"],
            default="standard",
            help="MinerU quality tier: flash (fastest), basic, standard (default), advanced (highest quality). Only used with --engine mineru.",
        )
        p.add_argument(
            "--ocr-mode",
            choices=["auto", "txt", "ocr"],
            default="auto",
            help="MinerU OCR mode: auto (default), txt (text only), ocr (force OCR). Only used with --engine mineru.",
        )

    @group.add("pdf", "Convert one or more PDF files to Markdown", configure=configure_pdf)
    def pdf(args: argparse.Namespace) -> None:
        sources = find_pdfs(args.inputs, recursive=args.recursive)
        
        if args.engine == "mineru":
            results = mineru_convert_pdfs(
                sources,
                args.output,
                overwrite=args.force,
                tier=args.tier,
                ocr_mode=args.ocr_mode,
                progress=_show,
            )
        else:
            results = convert_pdfs(sources, args.output, overwrite=args.force, progress=_show)

        converted = sum(result.status == "converted" for result in results)
        skipped = sum(result.status == "skipped" for result in results)
        failed = sum(result.status == "failed" for result in results)
        ui.info(f"Done: {converted} converted, {skipped} skipped, {failed} failed.")
        if failed:
            raise ConvertError(f"{failed} of {len(results)} file(s) could not be converted.")

    def configure_mineru(p: ShellParser) -> None:
        p.add_argument(
            "inputs",
            nargs="+",
            completion="path",
            help="PDF files, folders with PDFs, or patterns such as data/raw/*.pdf.",
        )
        p.add_argument(
            "-o",
            "--output",
            type=Path,
            default=DEFAULT_OUTPUT_DIR,
            completion="dir",
            help=f"Folder for the .md files (created if missing). Default: {DEFAULT_OUTPUT_DIR}",
        )
        p.add_argument("--recursive", action="store_true", help="Also look in the sub folders of folder inputs.")
        p.add_argument("--force", action="store_true", help="Overwrite .md files that already exist.")
        p.add_argument(
            "--tier",
            choices=["flash", "basic", "standard", "advanced"],
            default="standard",
            help="Quality tier: flash (fastest), basic, standard (default), advanced (highest quality).",
        )
        p.add_argument(
            "--ocr-mode",
            choices=["auto", "txt", "ocr"],
            default="auto",
            help="OCR mode: auto (default), txt (text only), ocr (force OCR).",
        )

    @group.add("mineru", "Convert PDFs to Markdown using MinerU (AI-powered)", configure=configure_mineru)
    def mineru(args: argparse.Namespace) -> None:
        sources = find_pdfs(args.inputs, recursive=args.recursive)
        results = mineru_convert_pdfs(
            sources,
            args.output,
            overwrite=args.force,
            tier=args.tier,
            ocr_mode=args.ocr_mode,
            progress=_show,
        )

        converted = sum(result.status == "converted" for result in results)
        skipped = sum(result.status == "skipped" for result in results)
        failed = sum(result.status == "failed" for result in results)
        ui.info(f"Done: {converted} converted, {skipped} skipped, {failed} failed.")
        if failed:
            raise ConvertError(f"{failed} of {len(results)} file(s) could not be converted.")


def _show(result: ConversionResult) -> None:
    """Print one result line; the messages already name the file they are about."""
    if result.status == "converted":
        ui.success(f"{result.source.name} -> {result.target} ({result.pages} page(s))")
    elif result.status == "skipped":
        ui.warn(result.message)
    else:
        ui.error(result.message)
