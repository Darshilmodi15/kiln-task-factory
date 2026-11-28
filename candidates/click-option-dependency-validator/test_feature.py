import click
import pytest
from click.testing import CliRunner


def test_option_requires_happy_path():
    @click.command()
    @click.option("--foo")
    @click.option("--bar", requires=["foo"])
    def cli(foo, bar):
        click.echo(f"bar={bar}, foo={foo}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--bar", "123", "--foo", "456"])
    assert result.exit_code == 0
    assert "bar=123, foo=456" in result.output


def test_option_requires_missing():
    @click.command()
    @click.option("--foo")
    @click.option("--bar", requires=["foo"])
    def cli(foo, bar):
        click.echo(f"bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--bar", "123"])
    assert result.exit_code != 0
    assert "requires" in result.output


def test_option_requires_set_to_default():
    @click.command()
    @click.option("--foo", default="default_foo")
    @click.option("--bar", requires=["foo"])
    def cli(foo, bar):
        click.echo(f"bar={bar}")

    runner = CliRunner()
    # Providing --bar while --foo is only at its default value should fail
    result = runner.invoke(cli, ["--bar", "123"])
    assert result.exit_code != 0
    assert "requires" in result.output


def test_option_requires_multiple_chain():
    @click.command()
    @click.option("--a")
    @click.option("--b", requires=["a"])
    @click.option("--c", requires=["b"])
    def cli(a, b, c):
        click.echo(f"c={c}")

    runner = CliRunner()
    # Missing 'b' when 'c' is given
    result = runner.invoke(cli, ["--c", "val"])
    assert result.exit_code != 0
    assert "requires" in result.output


def test_option_requires_flag_interaction():
    @click.command()
    @click.option("--verbose", is_flag=True)
    @click.option("--details", requires=["verbose"])
    def cli(verbose, details):
        click.echo("ok")

    runner = CliRunner()
    result = runner.invoke(cli, ["--details"])
    assert result.exit_code != 0
    assert "requires" in result.output

    result2 = runner.invoke(cli, ["--verbose", "--details"])
    assert result2.exit_code == 0
    assert "ok" in result2.output
