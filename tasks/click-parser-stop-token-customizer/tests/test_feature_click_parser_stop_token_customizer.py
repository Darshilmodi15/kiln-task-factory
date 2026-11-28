import click
import pytest
from click.testing import CliRunner


def test_custom_stop_token_basic():
    from click.parser import _OptionParser

    parser = _OptionParser(stop_tokens=["---"])
    opts, args, order = parser.parse_args(["---", "--help", "extra"])
    assert opts == {}
    assert args == ["---", "--help", "extra"]


def test_multiple_custom_stop_tokens():
    from click.parser import _OptionParser

    parser = _OptionParser(stop_tokens=["END", "STOP"])
    opts, args, order = parser.parse_args(["STOP", "arg1", "END", "arg2"])
    assert opts == {}
    assert args == ["STOP", "arg1", "END", "arg2"]


def test_custom_stop_token_multiple_occurrences():
    from click.parser import _OptionParser

    parser = _OptionParser(stop_tokens=["END"])
    opts, args, order = parser.parse_args(["--name", "Alice", "END", "END", "--name", "Bob"])
    assert opts == {"name": "Alice"}
    assert args == ["END", "--name", "Bob"]


def test_custom_stop_token_collision_with_option():
    from click.parser import _OptionParser

    parser = _OptionParser(stop_tokens=["--name"])
    parser.add_option(None, ["--name"], "name", action="store")
    opts, args, order = parser.parse_args(["--name", "Alice", "extra"])
    assert opts == {}
    assert args == ["--name", "Alice", "extra"]


def test_empty_or_none_stop_tokens_defaults():
    from click.parser import _OptionParser

    parser1 = _OptionParser(stop_tokens=None)
    assert parser1.stop_tokens == ("--",)

    parser2 = _OptionParser(stop_tokens=[])
    assert parser2.stop_tokens == ("--",)


def test_click_command_integration_custom_stop_token():
    from click.parser import _OptionParser

    @click.command()
    @click.option("--name", default="World")
    @click.argument("args", nargs=-1)
    def cli(name, args):
        click.echo(f"Name: {name}, Args: {args}")

    runner = CliRunner()
    # Test through standard click machinery if context or parser configuration is wrapped,
    # or directly test the parser parsing a stream where stop token separates options.
    parser = _OptionParser(stop_tokens=["END"])
    parser.add_option(None, ["--name"], "name", action="store")
    parser.add_argument(None, "args", nargs=-1)
    opts, args, order = parser.parse_args(["--name", "Alice", "END", "--name", "Bob"])
    assert opts == {"name": "Alice"}
    assert args == ["END", "--name", "Bob"]
