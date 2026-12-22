"""Tests for the ``convert pdf`` shell command, run the way users run it."""

from __future__ import annotations

from pathlib import Path

import pytest
from convert.cli import main
from convert.shell.commands import build_registry
from convert.shell.registry import CommandError


def test_convert_pdf_runs_from_the_launcher(build_report, tmp_path: Path, capsys):
    build_report("a.pdf", sections=1)
    build_report("b.pdf", sections=1)
    out = tmp_path / "md"

    code = main(["-c", f'convert pdf "{tmp_path / "*.pdf"}" -o "{out}"'])

    assert code == 0
    assert sorted(p.name for p in out.glob("*.md")) == ["a.md", "b.md"]
    assert "Done: 2 converted, 0 skipped, 0 failed." in capsys.readouterr().out


def test_failed_file_gives_nonzero_exit_but_converts_the_rest(build_report, build_blank, tmp_path: Path, capsys):
    build_report("good.pdf", sections=1)
    build_blank("scan.pdf")
    out = tmp_path / "md"

    code = main(["-c", f'convert pdf "{tmp_path}" -o "{out}"'])

    printed = capsys.readouterr().out
    assert code == 1
    assert (out / "good.md").exists()
    assert "'scan.pdf' has no extractable text" in printed
    assert "1 of 2 file(s) could not be converted" in printed


def test_existing_output_needs_force(build_report, tmp_path: Path, capsys):
    pdf = build_report("a.pdf", sections=1)
    out = tmp_path / "md"
    line = f'convert pdf "{pdf}" -o "{out}"'

    assert main(["-c", line]) == 0
    capsys.readouterr()
    assert main(["-c", line]) == 0
    assert "already exists" in capsys.readouterr().out
    assert main(["-c", line + " --force"]) == 0
    assert "Done: 1 converted" in capsys.readouterr().out


def test_missing_input_is_a_clear_error(tmp_path: Path, capsys):
    code = main(["-c", f'convert pdf "{tmp_path / "missing.pdf"}"'])

    assert code == 1
    assert "does not exist" in capsys.readouterr().out


def test_pdf_command_requires_an_input():
    registry = build_registry()

    with pytest.raises(CommandError, match="inputs"):
        registry.execute("convert pdf")


def test_default_output_folder_is_data_processed(build_report, tmp_path: Path, monkeypatch):
    pdf = build_report("a.pdf", sections=1)
    monkeypatch.chdir(tmp_path)

    assert main(["-c", f'convert pdf "{pdf}"']) == 0
    assert (tmp_path / "data" / "processed" / "markdown" / "a.md").exists()
