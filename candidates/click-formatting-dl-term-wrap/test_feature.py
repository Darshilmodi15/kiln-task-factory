import click
import pytest
from click.testing import CliRunner


def test_write_dl_wrap_term_false_default():
    formatter = click.formatting.HelpFormatter(width=60)
    rows = [("--very-long-option-name-that-exceeds", "Description text")]
    formatter.write_dl(rows, col_max=20)
    output = formatter.getvalue()
    # When wrap_term=False (default), long term goes on its own line
    lines = output.splitlines()
    assert len(lines) >= 2
    assert "--very-long-option-name-that-exceeds" in lines[0]
    assert "Description text" in lines[1]


def test_write_dl_wrap_term_true():
    formatter = click.formatting.HelpFormatter(width=60)
    rows = [("--very-long-option-name-that-exceeds", "Description text")]
    formatter.write_dl(rows, col_max=20, wrap_term=True)
    output = formatter.getvalue()
    lines = output.splitlines()
    # Term should be wrapped within col_max=20 rather than forcing a separate line for the whole term
    assert any("--very-long-" in line for line in lines)
    assert any("Description text" in line for line in lines)


def test_write_dl_wrap_term_empty_second():
    formatter = click.formatting.HelpFormatter(width=60)
    rows = [("--very-long-option-name-that-exceeds", "")]
    formatter.write_dl(rows, col_max=15, wrap_term=True)
    output = formatter.getvalue()
    assert "--very-long-" in output


def test_write_dl_wrap_term_with_indentation():
    formatter = click.formatting.HelpFormatter(width=60)
    formatter.indent()
    rows = [("--another-very-long-option", "Indented desc")]
    formatter.write_dl(rows, col_max=15, wrap_term=True)
    output = formatter.getvalue()
    assert "  " in output
    assert "Indented desc" in output


def test_write_dl_wrap_term_short_term():
    formatter = click.formatting.HelpFormatter(width=60)
    rows = [("-h, --help", "Show help and exit.")]
    formatter.write_dl(rows, col_max=30, wrap_term=True)
    output = formatter.getvalue()
    assert "-h, --help" in output
    assert "Show help and exit." in output


def test_write_dl_wrap_term_multiline_description():
    formatter = click.formatting.HelpFormatter(width=60)
    rows = [("--option", "Line one of description.\nLine two of description.")]
    formatter.write_dl(rows, col_max=20, wrap_term=True)
    output = formatter.getvalue()
    assert "Line one" in output
    assert "Line two" in output
