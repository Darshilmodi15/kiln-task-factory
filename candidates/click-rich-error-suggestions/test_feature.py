import click
import pytest
from click.testing import CliRunner


def test_bad_parameter_suggestions_choice():
    @click.command()
    @click.option("--color", type=click.Choice(["red", "green", "blue"]))
    def cli(color):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--color", "rd"])
    assert result.exit_code == 2
    assert "Did you mean 'red'?" in result.output


def test_bad_parameter_explicit_suggestions():
    ex = click.exceptions.BadParameter("invalid value 'foo'", suggestions=["bar", "baz", "food"])
    msg = ex.format_message()
    assert "Did you mean 'food'?" in msg


def test_bad_parameter_no_close_matches():
    @click.command()
    @click.option("--color", type=click.Choice(["red", "green", "blue"]))
    def cli(color):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--color", "xyz"])
    assert result.exit_code == 2
    assert "Did you mean" not in result.output


def test_bad_parameter_without_context_or_param():
    ex = click.exceptions.BadParameter("'rd' is invalid", suggestions=["red", "green"])
    msg = ex.format_message()
    assert "Invalid value: 'rd' is invalid. Did you mean 'red'?" in msg


def test_bad_parameter_custom_suggestions_list():
    @click.command()
    @click.option("--animal", type=click.Choice(["cat", "dog", "elephant"]))
    def cli(animal):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--animal", "elefant"])
    assert result.exit_code == 2
    assert "Did you mean 'elephant'?" in result.output
