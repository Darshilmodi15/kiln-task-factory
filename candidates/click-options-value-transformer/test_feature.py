import click
import pytest
from click.testing import CliRunner

def test_option_value_transform_basic():
    @click.command()
    @click.option("--name", value_transform=lambda s: s.strip().upper())
    def cli(name):
        click.echo(f"NAME:{name}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--name", "  alice  "])
    assert result.exit_code == 0
    assert "NAME:ALICE" in result.output

def test_option_value_transform_multiple():
    @click.command()
    @click.option("--tag", multiple=True, value_transform=lambda t: t.lower())
    def cli(tag):
        click.echo(f"TAGS:{','.join(tag)}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--tag", "PYTHON", "--tag", "CLICK"])
    assert result.exit_code == 0
    assert "TAGS:python,click" in result.output

def test_option_value_transform_nargs():
    @click.command()
    @click.option("--point", nargs=2, type=int, value_transform=lambda x: x * 10)
    def cli(point):
        click.echo(f"POINT:{point}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--point", "1", "2"])
    assert result.exit_code == 0
    assert "POINT:(10, 20)" in result.output

def test_option_value_transform_default():
    @click.command()
    @click.option("--val", default="hello", value_transform=lambda s: s.upper())
    def cli(val):
        click.echo(f"VAL:{val}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert "VAL:HELLO" in result.output

def test_option_value_transform_exception_raises_bad_parameter():
    def strict_transform(x):
        if x == "bad":
            raise ValueError("custom transform error")
        return x.upper()

    @click.command()
    @click.option("--val", value_transform=strict_transform)
    def cli(val):
        click.echo(f"VAL:{val}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--val", "bad"])
    assert result.exit_code != 0
    assert "custom transform error" in result.output
