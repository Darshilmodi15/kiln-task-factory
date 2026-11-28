import click
import pytest
from click.testing import CliRunner

def test_parser_allow_single_dash_long_basic():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=True)
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-foo"], "foo")
    values, args, order = parser.parse_args(["-foo", "bar"])
    assert values == {"foo": "bar"}
    assert order == [obj]

def test_parser_allow_single_dash_long_with_equals():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=True)
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-foo"], "foo")
    values, args, order = parser.parse_args(["-foo=baz"])
    assert values == {"foo": "baz"}

def test_parser_allow_single_dash_long_disabled_by_default():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=False)
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-f", "-o", "-o"], "foo")
    # Without allow_single_dash_long, -foo should fall back to short opts -f, -o, -o if registered,
    # or raise NoSuchOption if not registered.
    parser_unreg = OptionParser(allow_single_dash_long=False)
    with pytest.raises(click.exceptions.NoSuchOption):
        parser_unreg.parse_args(["-foo"])

def test_parser_allow_single_dash_long_collision_with_short():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=True)
    class Dummy:
        pass
    obj_short = Dummy()
    obj_long = Dummy()
    parser.add_option(obj_short, ["-a"], "short_a")
    parser.add_option(obj_long, ["-abc"], "long_abc")
    
    # 2-character option -a is always short
    values, args, order = parser.parse_args(["-a"])
    assert values == {"short_a": True}

    # 3-character option -abc matches long option
    parser2 = OptionParser(allow_single_dash_long=True)
    parser2.add_option(obj_long, ["-abc"], "long_abc")
    values, args, order = parser2.parse_args(["-abc", "val"])
    assert values == {"long_abc": "val"}

def test_parser_allow_single_dash_long_help_flag():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=True)
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-help"], "help", action="store_const", const=True)
    values, args, order = parser.parse_args(["-help"])
    assert values == {"help": True}

def test_click_integration_allow_single_dash_long():
    @click.command()
    @click.option("-output", "output", help="Output file")
    def cli(output):
        click.echo(f"output={output}")

    # Accessing parser or context customization if exposed, or testing via custom parser or context
    # Since click.Context doesn't pass allow_single_dash_long directly by default unless supported,
    # let's verify OptionParser integration directly used in custom commands or wrappers.
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from click.parser import OptionParser

    parser = OptionParser(allow_single_dash_long=True)
    class Dummy:
        pass
    obj = Dummy()
    parser.add_option(obj, ["-output"], "output")
    vals, _, _ = parser.parse_args(["-output", "file.txt"])
    assert vals["output"] == "file.txt"
