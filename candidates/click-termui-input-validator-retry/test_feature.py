import click
import pytest
from click.testing import CliRunner


def test_prompt_max_attempts_exceeded():
    runner = CliRunner()

    @click.command()
    def cli():
        click.prompt("Enter number", type=int, max_attempts=2)

    result = runner.invoke(cli, input="abc\nxyz\n")
    assert result.exit_code != 0
    assert "Maximum attempts exceeded" in result.output


def test_prompt_max_attempts_success_on_retry():
    runner = CliRunner()

    @click.command()
    def cli():
        val = click.prompt("Enter number", type=int, max_attempts=3)
        click.echo(f"Got: {val}")

    result = runner.invoke(cli, input="abc\n42\n")
    assert result.exit_code == 0
    assert "Got: 42" in result.output


def test_prompt_max_attempts_zero():
    runner = CliRunner()

    @click.command()
    def cli():
        click.prompt("Enter number", type=int, max_attempts=0)

    result = runner.invoke(cli, input="42\n")
    assert result.exit_code != 0
    assert "Maximum attempts exceeded" in result.output


def test_prompt_max_attempts_negative():
    runner = CliRunner()

    @click.command()
    def cli():
        click.prompt("Enter number", type=int, max_attempts=-1)

    result = runner.invoke(cli, input="42\n")
    assert result.exit_code != 0
    assert "Maximum attempts exceeded" in result.output


def test_prompt_confirmation_max_attempts():
    runner = CliRunner()

    @click.command()
    def cli():
        click.prompt("Password", confirmation_prompt=True, max_attempts=2)

    result = runner.invoke(cli, input="secret\nwrong\nsecret\nwrong\n")
    assert result.exit_code != 0
    assert "Maximum attempts exceeded" in result.output
