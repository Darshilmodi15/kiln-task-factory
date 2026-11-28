import click
import pytest
from click.testing import CliRunner


def test_prompt_validator_success():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt("Password", hide_input=True, validator=lambda s: len(s) >= 4)
            ),
        ),
        input="secret\n",
    )
    assert result.exit_code == 0
    assert "secret" in result.output


def test_prompt_validator_retry_then_success():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt("Password", hide_input=True, validator=lambda s: len(s) >= 6)
            ),
        ),
        input="abc\nsecurepassword\n",
    )
    assert result.exit_code == 0
    assert "Error: Invalid input." in result.output
    assert "securepassword" in result.output


def test_prompt_validator_raises_exception():
    runner = CliRunner()
    def bad_validator(s):
        raise ValueError("fail")

    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt("Password", hide_input=True, validator=bad_validator)
            ),
        ),
        input="somepass\n",
    )
    assert result.exit_code != 0


def test_prompt_validator_with_confirmation():
    runner = CliRunner()
    result = runner.invoke(
        click.Command(
            "test",
            callback=lambda: click.echo(
                click.prompt(
                    "Password",
                    hide_input=True,
                    confirmation_prompt=True,
                    validator=lambda s: len(s) >= 5,
                )
            ),
        ),
        input="short\nmysecure\nmysecure\n",
    )
    assert result.exit_code == 0
    assert "Error: Invalid input." in result.output
    assert "mysecure" in result.output
