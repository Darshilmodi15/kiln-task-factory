import click
import pytest
from click.testing import CliRunner


def test_write_box_basic():
    formatter = click.HelpFormatter(width=40)
    formatter.write_box("Hello world")
    output = formatter.getvalue()
    lines = output.splitlines()
    
    assert len(lines) == 3
    assert lines[0].startswith("+")
    assert lines[1].startswith("| Hello world")
    assert lines[2].startswith("+")


def test_write_box_with_indentation():
    formatter = click.HelpFormatter(width=50)
    formatter.indent()
    formatter.write_box("Indented box")
    output = formatter.getvalue()
    lines = output.splitlines()

    assert lines[0].startswith("  +")
    assert lines[1].startswith("  | Indented box")
    assert lines[2].startswith("  +")


def test_write_box_custom_width():
    formatter = click.HelpFormatter()
    formatter.write_box("Short", width=20)
    output = formatter.getvalue()
    lines = output.splitlines()

    # inner_width 20 -> border width 22 dashes
    assert lines[0] == "+" + "-" * 22 + "+"
    assert lines[1].startswith("| Short")
    assert lines[2] == "+" + "-" * 22 + "+"


def test_write_box_multiline_and_wrapping():
    formatter = click.HelpFormatter(width=25)
    formatter.write_box("This is a much longer sentence that should definitely wrap across multiple lines inside the box.")
    output = formatter.getvalue()
    lines = output.splitlines()

    # Should have top border, multiple content lines, bottom border
    assert len(lines) > 3
    assert lines[0].startswith("+")
    assert lines[-1].startswith("+")
    for line in lines[1:-1]:
        assert line.startswith("| ")
        assert line.endswith(" |")


def test_write_box_empty_text():
    formatter = click.HelpFormatter(width=30)
    formatter.write_box("")
    output = formatter.getvalue()
    lines = output.splitlines()

    assert len(lines) == 3
    assert lines[0].startswith("+")
    assert lines[1] == "|                            |"
    assert lines[2].startswith("+")


def test_click_command_integration_with_box():
    @click.command()
    def cli():
        """Command with a boxed warning."""
        formatter = click.HelpFormatter(width=38)
        formatter.write_box("NOTICE: Experimental feature")
        click.echo(formatter.getvalue())

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "+--------------------------------------+" in result.output
    assert "| NOTICE: Experimental feature         |" in result.output
