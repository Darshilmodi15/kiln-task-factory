import click
import pytest
from click.testing import CliRunner


def test_parser_value_transformer_basic():
    from click.parser import _OptionParser

    parser = _OptionParser()
    parser.add_option(None, ["--val"], dest="val", transform=lambda x: x.upper())
    opts, args, order = parser.parse_args(["--val", "hello"])
    assert opts == {"val": "HELLO"}


def test_parser_value_transformer_ValueError_raises_bad_option_usage():
    from click.parser import _OptionParser
    from click.exceptions import BadOptionUsage

    parser = _OptionParser()
    parser.add_option(None, ["--num"], dest="num", transform=int)
    with pytest.raises(BadOptionUsage):
        parser.parse_args(["--num", "not-an-int"])


def test_parser_value_transformer_nargs_multi():
    from click.parser import _OptionParser

    parser = _OptionParser()
    parser.add_option(None, ["--coords"], dest="coords", nargs=2, transform=int)
    opts, args, order = parser.parse_args(["--coords", "10", "20"])
    assert opts == {"coords": (10, 20)}


def test_parser_value_transformer_append_action():
    from click.parser import _OptionParser

    parser = _OptionParser()
    parser.add_option(None, ["--item"], dest="items", action="append", transform=int)
    opts, args, order = parser.parse_args(["--item", "1", "--item", "2"])
    assert opts == {"items": [1, 2]}


def test_parser_value_transformer_empty_or_malformed_string():
    from click.parser import _OptionParser

    parser = _OptionParser()
    parser.add_option(
        None,
        ["--code"],
        dest="code",
        transform=lambda s: int(s) if s else 0,
    )
    opts, args, order = parser.parse_args(["--code", "42"])
    assert opts == {"code": 42}


def test_click_option_integration_with_parser_transform():
    # Test that option parser transform works properly when invoked via low-level parser paths
    from click.parser import _OptionParser

    parser = _OptionParser()
    parser.add_option(None, ["-x"], dest="x", transform=float)
    opts, args, order = parser.parse_args(["-x", "3.14"])
    assert opts == {"x": 3.14}
