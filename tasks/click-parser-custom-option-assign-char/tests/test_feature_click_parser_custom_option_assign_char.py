import click
import pytest
from click.testing import CliRunner


def test_parser_default_assign_char_still_works():
    from click.parser import _OptionParser

    parser = _OptionParser()
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["--foo"], dest="foo")
    opts, args, order = parser.parse_args(["--foo=bar"])
    assert opts == {"foo": "bar"}


def test_parser_custom_assign_char_colon():
    from click.parser import _OptionParser

    parser = _OptionParser(assign_chars=":")
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["--foo"], dest="foo")
    opts, args, order = parser.parse_args(["--foo:bar"])
    assert opts == {"foo": "bar"}


def test_parser_custom_assign_chars_multiple():
    from click.parser import _OptionParser

    parser = _OptionParser(assign_chars="=;:")
    class Dummy:
        pass
    obj1 = Dummy()
    obj2 = Dummy()
    obj3 = Dummy()
    parser.add_option(obj1, ["--a"], dest="a")
    parser.add_option(obj2, ["--b"], dest="b")
    parser.add_option(obj3, ["--c"], dest="c")

    opts, args, order = parser.parse_args(["--a=1", "--b;2", "--c:3"])
    assert opts == {"a": "1", "b": "2", "c": "3"}


def test_parser_assign_char_inside_value():
    from click.parser import _OptionParser

    parser = _OptionParser(assign_chars="=")
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["--url"], dest="url")
    opts, args, order = parser.parse_args(["--url=http://example.com/?a=1&b=2"])
    assert opts == {"url": "http://example.com/?a=1&b=2"}


def test_parser_short_options_unaffected():
    from click.parser import _OptionParser

    parser = _OptionParser(assign_chars=":")
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-o"], dest="o", nargs=1)
    # Short option taking value should still consume next arg or handle correctly
    opts, args, order = parser.parse_args(["-o", "val"])
    assert opts == {"o": "val"}


def test_click_integration_custom_assign_chars():
    @click.command()
    @click.option("--name", type=str)
    def cli(name):
        click.echo(f"Hello {name}")

    # Patch OptionParser creation in Context or Command if needed, or test custom parser via custom command
    class CustomCommand(click.Command):
        def make_parser(self, ctx):
            parser = super().make_parser(ctx)
            parser.assign_chars = "=:"
            return parser

    @click.command(cls=CustomCommand)
    @click.option("--name", type=str)
    def custom_cli(name):
        click.echo(f"Hello {name}")

    runner = CliRunner()
    result = runner.invoke(custom_cli, ["--name:World"])
    assert result.exit_code == 0
    assert "Hello World" in result.output
