import click
import pytest
from click.testing import CliRunner


def test_option_conflict_group_basic():
    @click.command()
    @click.option("--foo", conflict_group="mode", is_flag=True)
    @click.option("--bar", conflict_group="mode", is_flag=True)
    def cli(foo, bar):
        click.echo(f"foo={foo}, bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--foo", "--bar"])
    assert result.exit_code != 0
    assert "mutually exclusive" in result.output


def test_option_conflict_group_single_option():
    @click.command()
    @click.option("--foo", conflict_group="mode", is_flag=True)
    @click.option("--bar", conflict_group="mode", is_flag=True)
    def cli(foo, bar):
        click.echo(f"foo={foo}, bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--foo"])
    assert result.exit_code == 0
    assert "foo=True, bar=False" in result.output


def test_option_conflict_group_with_defaults():
    @click.command()
    @click.option("--foo", conflict_group="mode", default=False, is_flag=True)
    @click.option("--bar", conflict_group="mode", default=False, is_flag=True)
    def cli(foo, bar):
        click.echo(f"foo={foo}, bar={bar}")

    runner = CliRunner()
    # Providing neither should use defaults without triggering conflict
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "foo=False, bar=False" in result.output

    # Providing one explicit option should work even if the other has a default
    result = runner.invoke(cli, ["--foo"])
    assert result.exit_code == 0
    assert "foo=True, bar=False" in result.output


def test_option_conflict_group_three_options():
    @click.command()
    @click.option("-a", conflict_group="group1", is_flag=True)
    @click.option("-b", conflict_group="group1", is_flag=True)
    @click.option("-c", conflict_group="group1", is_flag=True)
    def cli(a, b, c):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["-a", "-c"])
    assert result.exit_code != 0
    assert "mutually exclusive" in result.output


def test_option_conflict_group_independent_groups():
    @click.command()
    @click.option("--foo", conflict_group="g1", is_flag=True)
    @click.option("--bar", conflict_group="g1", is_flag=True)
    @click.option("--baz", conflict_group="g2", is_flag=True)
    @click.option("--qux", conflict_group="g2", is_flag=True)
    def cli(foo, bar, baz, qux):
        click.echo("OK")

    runner = CliRunner()
    result = runner.invoke(cli, ["--foo", "--baz"])
    assert result.exit_code == 0
    assert "OK" in result.output
