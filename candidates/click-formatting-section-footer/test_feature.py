import click
import pytest
from click.testing import CliRunner


def test_write_footer_basic():
    formatter = click.HelpFormatter(width=60)
    formatter.write_text("Some main body text.")
    formatter.write_footer("Note: Please report bugs upstream.")
    output = formatter.getvalue()
    assert "Some main body text." in output
    assert "Note: Please report bugs upstream." in output
    # Footer should be preceded by a blank line
    lines = output.splitlines()
    assert lines[-1] == "Note: Please report bugs upstream."


def test_write_footer_empty_ignored():
    formatter = click.HelpFormatter(width=60)
    formatter.write_text("Hello")
    formatter.write_footer("")
    formatter.write_footer("   ")
    output = formatter.getvalue()
    # Should only have the body text and its trailing newline, no extra spacing for empty footers
    assert output.strip() == "Hello"


def test_write_footer_with_indent_increment():
    formatter = click.HelpFormatter(width=60)
    formatter.indent()  # indent by 2
    formatter.write_footer("Indented footer note.", indent_increment=2)
    output = formatter.getvalue()
    # Current indent is 2, increment is 2 -> total indent 4 spaces
    assert "    Indented footer note." in output


def test_write_footer_multiline_and_wrapping():
    formatter = click.HelpFormatter(width=40)
    long_text = "This is a very long footer text that should definitely wrap across multiple lines when the formatter width is set to a relatively small value."
    formatter.write_footer(long_text)
    output = formatter.getvalue()
    lines = [line for line in output.splitlines() if line.strip()]
    assert len(lines) > 1
    for line in lines:
        assert len(line) <= 40


def test_write_footer_multiple_calls():
    formatter = click.HelpFormatter(width=60)
    formatter.write_footer("First footer note.")
    formatter.write_footer("Second footer note.")
    output = formatter.getvalue()
    lines = output.splitlines()
    # Both should be present, separated properly
    assert "First footer note." in output
    assert "Second footer note." in output


def test_write_footer_preserves_paragraphs():
    formatter = click.HelpFormatter(width=60)
    footer_text = "Paragraph one.\n\nParagraph two."
    formatter.write_footer(footer_text)
    output = formatter.getvalue()
    assert "Paragraph one." in output
    assert "Paragraph two." in output
    # Check that there is an empty line between the paragraphs
    assert "\n\n" in output
