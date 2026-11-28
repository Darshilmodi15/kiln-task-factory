import click
import pytest
from click.testing import CliRunner


def test_tuple_custom_delimiter_happy_path():
    @click.command()
    @click.option("--point", type=click.Tuple([int, int], delimiter=","))
    def cli(point):
        click.echo(f"x={point[0]}, y={point[1]}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--point", "10,20"])
    assert result.exit_code == 0
    assert result.output.strip() == "x=10, y=20"


def test_tuple_custom_delimiter_different_types():
    @click.command()
    @click.option("--item", type=click.Tuple([str, int, float], delimiter=":"))
    def cli(item):
        click.echo(f"{item[0]}-{item[1]}-{item[2]}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--item", "hello:42:3.14"])
    assert result.exit_code == 0
    assert result.output.strip() == "hello-42-3.14"


def test_tuple_custom_delimiter_wrong_length():
    @click.command()
    @click.option("--point", type=click.Tuple([int, int], delimiter=","))
    def cli(point):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--point", "10,20,30"])
    assert result.exit_code != 0
    assert "2 values are required, but 3 were given" in result.output


def test_tuple_custom_delimiter_to_info_dict():
    t_type = click.Tuple([int, int], delimiter=",")
    info = t_type.to_info_dict()
    assert info["delimiter"] == ","
    assert len(info["types"]) == 2


def test_tuple_custom_delimiter_consecutive_and_boundaries():
    @click.command()
    @click.option("--data", type=click.Tuple([str, str, str], delimiter="|"))
    def cli(data):
        click.echo(repr(data))

    runner = CliRunner()
    result = runner.invoke(cli, ["--data", "a||c"])
    assert result.exit_code == 0
    assert result.output.strip() == "('a', '', 'c')"


def test_tuple_custom_delimiter_with_argument():
    @click.command()
    @click.argument("coords", type=click.Tuple([int, int], delimiter=";"))
    def cli(coords):
        click.echo(f"x={coords[0]}, y={coords[1]}")

    runner = CliRunner()
    result = runner.invoke(cli, ["100;200"])
    assert result.exit_code == 0
    assert result.output.strip() == "x=100, y=200"
