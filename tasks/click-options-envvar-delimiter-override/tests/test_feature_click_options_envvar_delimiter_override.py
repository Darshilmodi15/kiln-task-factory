import click
import pytest
from click.testing import CliRunner


def test_option_envvar_delimiter_basic(monkeypatch):
    monkeypatch.setenv("TEST_VALS", "foo,bar,baz")

    @click.command()
    @click.option("--val", envvar="TEST_VALS", multiple=True, envvar_delimiter=",")
    def cli(val):
        click.echo(f"VALS: {val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "VALS: ('foo', 'bar', 'baz')" in result.output


def test_option_envvar_delimiter_semicolon(monkeypatch):
    monkeypatch.setenv("TEST_VALS", "apple;banana;cherry")

    @click.command()
    @click.option("--val", envvar="TEST_VALS", multiple=True, envvar_delimiter=";")
    def cli(val):
        click.echo(f"VALS: {val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "VALS: ('apple', 'banana', 'cherry')" in result.output


def test_option_envvar_delimiter_none_fallback(monkeypatch):
    monkeypatch.setenv("TEST_VALS", "foo bar baz")

    @click.command()
    @click.option("--val", envvar="TEST_VALS", multiple=True)
    def cli(val):
        click.echo(f"VALS: {val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "VALS: ('foo', 'bar', 'baz')" in result.output


def test_option_envvar_delimiter_empty_segments(monkeypatch):
    monkeypatch.setenv("TEST_VALS", "a,,b")

    @click.command()
    @click.option("--val", envvar="TEST_VALS", multiple=True, envvar_delimiter=",")
    def cli(val):
        click.echo(f"VALS: {val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "VALS: ('a', '', 'b')" in result.output


def test_option_envvar_delimiter_single_value_ignored(monkeypatch):
    monkeypatch.setenv("TEST_VALS", "foo,bar")

    @click.command()
    @click.option("--val", envvar="TEST_VALS", envvar_delimiter=",")
    def cli(val):
        click.echo(f"VAL: {val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    # Single value option should not split by delimiter
    assert "VAL: foo,bar" in result.output


def test_option_envvar_delimiter_with_type_conversion(monkeypatch):
    monkeypatch.setenv("TEST_NUMS", "10,20,30")

    @click.command()
    @click.option("--num", envvar="TEST_NUMS", type=int, multiple=True, envvar_delimiter=",")
    def cli(num):
        click.echo(f"NUMS: {sum(num)}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "NUMS: 60" in result.output
