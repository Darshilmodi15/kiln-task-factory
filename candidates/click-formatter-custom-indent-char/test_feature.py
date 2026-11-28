import click
import pytest
from click.testing import CliRunner


def test_help_formatter_custom_indent_char():
    formatter = click.HelpFormatter(indent_increment=1, indent_char="--")
    with formatter.section("Commands"):
        formatter.write_text("foo bar")

    output = formatter.getvalue()
    assert "--Commands:\n" in output
    assert "--foo bar\n" in output


def test_help_formatter_empty_indent_char_fallback():
    formatter = click.HelpFormatter(indent_increment=2, indent_char="")
    assert formatter.indent_char == " "
    formatter.indent()
    formatter.write_heading("Test")
    output = formatter.getvalue()
    assert "  Test:\n" in output


def test_help_formatter_multi_char_nesting():
    formatter = click.HelpFormatter(indent_increment=1, indent_char="> ")
    formatter.indent()
    formatter.indent()
    formatter.write_heading("Nested")
    output = formatter.getvalue()
    assert "> > Nested:\n" in output


def test_help_formatter_write_dl_custom_indent():
    formatter = click.HelpFormatter(indent_increment=1, indent_char="*")
    formatter.indent()
    formatter.write_dl([("-v", "Enable verbose mode.")])
    output = formatter.getvalue()
    assert "* -v" in output


def test_cli_help_with_custom_formatter(monkeypatch):
    class CustomHelpFormatter(click.HelpFormatter):
        def __init__(self, *args, **kwargs):
            kwargs["indent_char"] = "#"
            super().__init__(*args, **kwargs)

    @click.group()
    def cli():
        """A test CLI."""

    @cli.command()
    def sub():
        """A subcommand."""

    monkeypatch.setattr(click.core, "HelpFormatter", CustomHelpFormatter)

    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "#Commands:\n" in result.output
    assert "#  sub" in result.output


def test_help_formatter_write_usage_custom_indent():
    formatter = click.HelpFormatter(indent_increment=2, indent_char=".")
    formatter.indent()
    formatter.write_usage("myprog", "[OPTIONS]")
    output = formatter.getvalue()
    assert "..Usage: myprog [OPTIONS]\n" in output
