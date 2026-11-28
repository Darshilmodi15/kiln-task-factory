import click
import pytest
from click.testing import CliRunner


def test_prompt_format_default_basic():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Value",
                    default="secret",
                    format_default=lambda x: x.upper(),
                )
            ),
        ),
        input="\n",
    )
    assert result.exit_code == 0
    assert "Value [SECRET]: " in result.output
    assert "secret" in result.output


def test_prompt_format_default_non_string_return():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Count",
                    default=42,
                    format_default=lambda x: x * 10,
                )
            ),
        ),
        input="\n",
    )
    assert result.exit_code == 0
    assert "Count [420]: " in result.output


def test_prompt_format_default_combined_with_show_default_false():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Value",
                    default="secret",
                    show_default=False,
                    format_default=lambda x: x.upper(),
                )
            ),
        ),
        input="hello\n",
    )
    assert result.exit_code == 0
    assert "[SECRET]" not in result.output
    assert "Value: " in result.output


def test_prompt_format_default_complex_object():
    class CustomObj:
        def __str__(self):
            return "custom"

    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Obj",
                    default=CustomObj(),
                    format_default=lambda x: f"OBJ-{x}",
                )
            ),
        ),
        input="\n",
    )
    assert result.exit_code == 0
    assert "Obj [OBJ-custom]: " in result.output


def test_prompt_format_default_string_show_default_override():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Value",
                    default="secret",
                    show_default="custom-string",
                    format_default=lambda x: x.upper(),
                )
            ),
        ),
        input="\n",
    )
    assert result.exit_code == 0
    assert "[(custom-string)]" in result.output
    assert "[SECRET]" not in result.output
