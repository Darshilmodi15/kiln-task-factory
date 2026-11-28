import click
import pytest
from click.testing import CliRunner


def test_confirm_timeout_expires():
    runner = CliRunner()

    @click.command()
    def cli():
        res = click.confirm("Proceed?", default=True, timeout=0.01)
        click.echo(f"Result: {res}")

    result = runner.invoke(cli, input="", catch_exceptions=False)
    assert "Result: True" in result.output


def test_confirm_timeout_expires_false_default():
    runner = CliRunner()

    @click.command()
    def cli():
        res = click.confirm("Proceed?", default=False, timeout=0.01)
        click.echo(f"Result: {res}")

    result = runner.invoke(cli, input="", catch_exceptions=False)
    assert "Result: False" in result.output


def test_confirm_timeout_user_input_before_timeout():
    runner = CliRunner()

    @click.command()
    def cli():
        res = click.confirm("Proceed?", default=False, timeout=5.0)
        click.echo(f"Result: {res}")

    result = runner.invoke(cli, input="y\n", catch_exceptions=False)
    assert "Result: True" in result.output


def test_confirm_timeout_abort_on_false_default():
    runner = CliRunner()

    @click.command()
    def cli():
        click.confirm("Proceed?", default=False, abort=True, timeout=0.01)

    result = runner.invoke(cli, input="")
    assert result.exit_code != 0


def test_confirm_timeout_none_default_ignored_or_loops():
    runner = CliRunner()

    @click.command()
    def cli():
        # When default is None and timeout occurs, if select isn't available or in test runner,
        # it falls back to standard prompt reading (which gets EOF and exits or prompts).
        res = click.confirm("Proceed?", default=None, timeout=0.01)
        click.echo(f"Result: {res}")

    # Providing 'y' after timeout falls back to normal prompt
    result = runner.invoke(cli, input="y\n", catch_exceptions=False)
    assert "Result: True" in result.output
