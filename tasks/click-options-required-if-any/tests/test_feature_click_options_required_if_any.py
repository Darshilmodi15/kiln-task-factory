import click
import pytest
from click.testing import CliRunner

def test_required_if_any_basic():
    @click.command()
    @click.option("--foo")
    @click.option("--bar", required_if_any=["foo"])
    def cli(foo, bar):
        click.echo(f"foo={foo}, bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--foo", "123"])
    assert result.exit_code != 0
    assert "Missing option" in result.output or "bar" in result.output

    result2 = runner.invoke(cli, ["--foo", "123", "--bar", "456"])
    assert result2.exit_code == 0
    assert "foo=123, bar=456" in result2.output

    result3 = runner.invoke(cli, [])
    assert result3.exit_code == 0

def test_required_if_any_with_default_dependent():
    @click.command()
    @click.option("--foo", default="default_val")
    @click.option("--bar", required_if_any=["foo"])
    def cli(foo, bar):
        click.echo(f"bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0

def test_required_if_any_multiple_options():
    @click.command()
    @click.option("--foo")
    @click.option("--baz")
    @click.option("--bar", required_if_any=["foo", "baz"])
    def cli(foo, baz, bar):
        click.echo("ok")

    runner = CliRunner()
    result = runner.invoke(cli, ["--baz", "val"])
    assert result.exit_code != 0

    result2 = runner.invoke(cli, ["--foo", "val", "--bar", "other"])
    assert result2.exit_code == 0
