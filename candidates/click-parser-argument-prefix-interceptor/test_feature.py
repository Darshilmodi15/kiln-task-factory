import click
import pytest
from click.testing import CliRunner

def test_custom_prefix_chars_basic():
    from click.parser import _OptionParser
    from click.core import Option

    parser = _OptionParser(prefix_chars="+/")
    opt = Option(["+foo", "/bar"])
    parser.add_option(opt, ["+foo", "/bar"], dest="foo", action="store_true")

    opts, args, order = parser.parse_args(["+foo", "arg1"])
    assert opts == {"foo": True}
    assert args == ["arg1"]
    assert order == [opt]

def test_empty_prefix_chars():
    from click.parser import _OptionParser
    from click.core import Option

    parser = _OptionParser(prefix_chars="")
    opt = Option(["-foo"])
    parser.add_option(opt, ["-foo"], dest="foo", action="store_true")

    opts, args, order = parser.parse_args(["-foo"])
    assert opts == {}
    assert args == ["-foo"]

def test_single_vs_double_prefix_precedence():
    from click.parser import _OptionParser
    from click.core import Option

    parser = _OptionParser(prefix_chars="+")
    opt = Option(["+foo", "++foo"])
    parser.add_option(opt, ["+foo", "++foo"], dest="foo", action="store_true")

    opts, args, order = parser.parse_args(["++foo"])
    assert opts == {"foo": True}

def test_custom_prefix_short_and_long_options():
    from click.parser import _OptionParser
    from click.core import Option

    parser = _OptionParser(prefix_chars="/")
    opt1 = Option(["/f"])
    opt2 = Option(["/file"])
    parser.add_option(opt1, ["/f"], dest="f", action="store_true")
    parser.add_option(opt2, ["/file"], dest="file", action="store")

    opts, args, order = parser.parse_args(["/f", "/file", "test.txt"])
    assert opts == {"f": True, "file": "test.txt"}
    assert args == []

def test_custom_prefix_with_values():
    from click.parser import _OptionParser
    from click.core import Option

    parser = _OptionParser(prefix_chars="+")
    opt = Option(["+val"])
    parser.add_option(opt, ["+val"], dest="val", action="store", nargs=1)

    opts, args, order = parser.parse_args(["+val", "hello"])
    assert opts == {"val": "hello"}
    assert args == []

def test_multiple_custom_prefixes_click_command():
    @click.command(context_settings={"prefix_chars": "+/"})
    @click.option("+foo", is_flag=True)
    @click.option("/bar", is_flag=True)
    def cli(foo, bar):
        click.echo(f"foo={foo}, bar={bar}")

    runner = CliRunner()
    result = runner.invoke(cli, ["+foo", "/bar"])
    assert result.exit_code == 0
    assert "foo=True, bar=True" in result.output
