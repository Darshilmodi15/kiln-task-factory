import click
import pytest
from click.testing import CliRunner
from click.formatting import HelpFormatter


def test_write_divider_default():
    formatter = HelpFormatter(width=40)
    formatter.write_divider()
    assert formatter.getvalue() == "----------------------------------------\n"


def test_write_divider_custom_char():
    formatter = HelpFormatter(width=30)
    formatter.write_divider(char="=")
    assert formatter.getvalue() == "==============================\n"


def test_write_divider_explicit_width():
    formatter = HelpFormatter(width=50)
    formatter.write_divider(char="-", width=15)
    assert formatter.getvalue() == "---------------`\n".replace("`", "")  # 15 dashes


def test_write_divider_with_indentation():
    formatter = HelpFormatter(width=40)
    formatter.indent()
    formatter.write_divider(char="~", width=20)
    assert formatter.getvalue() == "  ~~~~~~~~~~~~~~~~----\n"


def test_write_divider_multibyte_char():
    formatter = HelpFormatter(width=20)
    formatter.write_divider(char="+=", width=10)
    assert formatter.getvalue() == "+=+=+=+=+=\n"


def test_write_divider_zero_len_fallback():
    formatter = HelpFormatter(width=10)
    formatter.write_divider(char="", width=5)
    assert formatter.getvalue() == "-----`\n".replace("`", "")


def test_click_integration_help_divider():
    @click.command()
    def cli() -> None:
        """A command with a custom help formatter override."""
        pass

    class CustomCommand(click.Command):
        def format_help(self, ctx, formatter):
            self.format_help_text(ctx, formatter)
            formatter.write_divider(char="*", width=20)
            self.format_options(ctx, formatter)

    cmd = CustomCommand(name="test", help="Test help.")
    result = CliRunner().invoke(cmd, ["--help"])
    assert result.exit_code == 0
    assert "********************" in result.output
