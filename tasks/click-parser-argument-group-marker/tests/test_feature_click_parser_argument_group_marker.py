import click
import pytest
from click.testing import CliRunner


def test_argument_marker_basic():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.add_argument_marker("---")
    
    opt_obj = object()
    arg_obj = object()
    parser.add_option(opt_obj, ["-v", "--verbose"], dest="verbose", action="store_const", const=True)
    parser.add_argument(arg_obj, dest="filename", nargs=1)

    opts, args, order = parser.parse_args(["-v", "---", "--verbose", "file.txt"])
    assert opts.get("verbose") is True
    assert args == ["--verbose", "file.txt"]


def test_argument_marker_custom_string():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.add_argument_marker("@@@")

    arg_obj = object()
    parser.add_argument(arg_obj, dest="items", nargs=-1)

    opts, args, order = parser.parse_args(["@@@", "-f", "foo", "bar"])
    assert args == ["-f", "foo", "bar"]


def test_multiple_argument_markers():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.add_argument_marker("---")
    parser.add_argument_marker("===")

    arg_obj = object()
    parser.add_argument(arg_obj, dest="rest", nargs=-1)

    opts, args, order = parser.parse_args(["===", "-x", "y"])
    assert args == ["-x", "y"]

    opts2, args2, order2 = parser.parse_args(["---", "-a", "b"])
    assert args2 == ["-a", "b"]


def test_marker_at_start():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.add_argument_marker("---")

    arg_obj = object()
    parser.add_argument(arg_obj, dest="files", nargs=-1)

    opts, args, order = parser.parse_args(["---", "--help", "hello.txt"])
    assert opts == {}
    assert args == ["--help", "hello.txt"]


def test_marker_with_interspersed_args_disabled():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.allow_interspersed_args = False
    parser.add_argument_marker("---")

    arg_obj = object()
    parser.add_argument(arg_obj, dest="val", nargs=-1)

    opts, args, order = parser.parse_args(["---", "a", "b"])
    assert args == ["a", "b"]


def test_click_integration_with_argument_marker():
    from click.parser import _OptionParser
    parser = _OptionParser()
    parser.add_argument_marker("---")
    
    opt_obj = object()
    arg_obj = object()
    parser.add_option(opt_obj, ["--name", "-n"], dest="name", action="store")
    parser.add_argument(arg_obj, dest="extra", nargs=-1)

    opts, largs, order = parser.parse_args(["-n", "Alice", "---", "-n", "Bob", "file.txt"])
    assert opts.get("name") == "Alice"
    assert largs == ["-n", "Bob", "file.txt"]
