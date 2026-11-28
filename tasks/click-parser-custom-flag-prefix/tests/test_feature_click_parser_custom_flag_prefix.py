import click
import pytest
from click.testing import CliRunner


def test_custom_secondary_prefix_basic():
    from click.parser import _OptionParser

    parser = _OptionParser(secondary_prefix="/")
    class Dummy:
        _flag_needs_value = False

    dummy = Dummy()
    parser.add_option(dummy, ["/v", "/version"], "version", action="store_const", const=True)
    opts, args, order = parser.parse_args(["/v"])
    assert opts == {"version": True}
    assert args == []


def test_custom_secondary_prefix_with_value():
    from click.parser import _OptionParser

    parser = _OptionParser(secondary_prefix="+")
    class Dummy:
        _flag_needs_value = False

    dummy = Dummy()
    parser.add_option(dummy, ["+name"], "name", action="store")
    opts, args, order = parser.parse_args(["+name", "click"])
    assert opts == {"name": "click"}
    assert args == []


def test_custom_secondary_prefix_with_equals():
    from click.parser import _OptionParser

    parser = _OptionParser(secondary_prefix="/")
    class Dummy:
        _flag_needs_value = False

    dummy = Dummy()
    parser.add_option(dummy, ["/output"], "output", action="store")
    opts, args, order = parser.parse_args(["/output=file.txt"])
    assert opts == {"output": "file.txt"}
    assert args == []


def test_custom_secondary_prefix_short_and_long():
    from click.parser import _OptionParser

    parser = _OptionParser(secondary_prefix="/")
    class Dummy:
        _flag_needs_value = False

    dummy = Dummy()
    parser.add_option(dummy, ["/f", "/file"], "file", action="store")
    opts, args, order = parser.parse_args(["/f", "test.py"])
    assert opts == {"file": "test.py"}

    opts2, args2, order2 = parser.parse_args(["/file", "main.py"])
    assert opts2 == {"file": "main.py"}


def test_custom_secondary_prefix_no_conflict_with_dash():
    from click.parser import _OptionParser

    parser = _OptionParser(secondary_prefix="/")
    class Dummy:
        _flag_needs_value = False

    dummy = Dummy()
    parser.add_option(dummy, ["--verbose", "/v"], "verbose", action="store_const", const=True)
    
    opts, args, order = parser.parse_args(["--verbose"])
    assert opts == {"verbose": True}

    opts2, args2, order2 = parser.parse_args(["/v"])
    assert opts2 == {"verbose": True}
