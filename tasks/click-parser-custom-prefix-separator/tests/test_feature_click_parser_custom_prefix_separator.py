import click
import pytest
from click.testing import CliRunner


def test_parser_custom_separator_colon():
    from click.parser import OptionParser
    from click.core import Option

    parser = OptionParser(value_separator=":")
    opt_obj = Option(["--foo"], dest="foo")
    parser.add_option(opt_obj, ["--foo"], dest="foo", action="store")

    opts, args, order = parser.parse_args(["--foo:bar"])
    assert opts == {"foo": "bar"}
    assert order == [opt_obj]


def test_parser_custom_separator_equals_default():
    from click.parser import OptionParser
    from click.core import Option

    parser = OptionParser()
    opt_obj = Option(["--foo"], dest="foo")
    parser.add_option(opt_obj, ["--foo"], dest="foo", action="store")

    opts, args, order = parser.parse_args(["--foo=bar"])
    assert opts == {"foo": "bar"}


def test_parser_custom_separator_disabled_empty():
    from click.parser import OptionParser
    from click.core import Option

    parser = OptionParser(value_separator="")
    opt_obj = Option(["--foo"], dest="foo")
    parser.add_option(opt_obj, ["--foo"], dest="foo", action="store")

    # With empty separator, --foo=bar should be treated as unknown option or error/largs
    opts, args, order = parser.parse_args(["--foo=bar"])
    assert "foo" not in opts


def test_parser_multiple_consecutive_separators():
    from click.parser import OptionParser
    from click.core import Option

    parser = OptionParser(value_separator="=")
    opt_obj = Option(["--foo"], dest="foo")
    parser.add_option(opt_obj, ["--foo"], dest="foo", action="store")

    opts, args, order = parser.parse_args(["--foo==bar"])
    assert opts == {"foo": "=bar"}


def test_parser_flag_with_separator_raises_error():
    from click.parser import OptionParser
    from click.core import Option

    parser = OptionParser(value_separator="=")
    opt_obj = Option(["--flag"], dest="flag", action="store_const", const=True)
    parser.add_option(opt_obj, ["--flag"], dest="flag", action="store_const", const=True)

    with pytest.raises(click.BadOptionUsage):
        parser.parse_args(["--flag=value"])


def test_click_integration_custom_separator():
    @click.command()
    @click.option("--name", default="World")
    def cli(name):
        click.echo(f"Hello {name}!")

    # Click uses standard parser by default (separator = "=")
    runner = CliRunner()
    result = runner.invoke(cli, ["--name=Click"])
    assert result.exit_code == 0
    assert result.output == "Hello Click!\n"
