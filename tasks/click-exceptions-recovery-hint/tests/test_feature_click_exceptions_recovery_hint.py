import click
import pytest
from click.testing import CliRunner


def test_click_exception_hint_attribute_and_formatter():
    exc = click.ClickException("base error", hint="run setup")
    assert exc.hint == "run setup"
    assert exc.format_hint() == "run setup"

    exc_empty = click.ClickException("base error", hint="")
    assert exc_empty.format_hint() is None

    exc_none = click.ClickException("base error")
    assert exc_none.hint is None
    assert exc_none.format_hint() is None


def test_click_exception_show_with_hint():
    exc = click.ClickException("something failed", hint="check network connection")
    res = exc.format_hint()
    assert res == "check network connection"

    import io
    buf = io.StringIO()
    exc.show(file=buf)
    output = buf.getvalue()
    assert "Error: something failed" in output
    assert "Hint: check network connection" in output


def test_usage_error_with_recovery_hint():
    @click.command()
    def cli():
        raise click.UsageError("invalid state", hint="run --help or check config")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 2
    assert "Error: invalid state" in result.output
    assert "Hint: run --help or check config" in result.output


def test_bad_parameter_with_hint():
    @click.command()
    @click.option("--count", type=int)
    def cli(count):
        raise click.BadParameter("must be positive", param_hint="count", hint="provide an integer >= 1")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 2
    assert "Invalid value for 'count': must be positive" in result.output
    assert "Hint: provide an integer >= 1" in result.output


def test_no_such_option_with_hint():
    @click.command()
    @click.option("--foo")
    def cli(foo):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--bar"], catch_exceptions=False)
    # Raising NoSuchOption directly with hint
    try:
        raise click.NoSuchOption("--bar", hint="did you mean --foo?")
    except click.NoSuchOption as e:
        buf = io_buf = __import__("io").StringIO()
        e.show(file=io_buf)
        output = io_buf.getvalue()
        assert "No such option '--bar'." in output
        assert "Hint: did you mean --foo?" in output


def test_missing_parameter_with_hint():
    @click.command()
    def cli():
        raise click.MissingParameter(message="required value missing", param_type="option", param_hint="secret", hint="set env var MY_SECRET")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 2
    assert "Missing option secret" in result.output
    assert "Hint: set env var MY_SECRET" in result.output
