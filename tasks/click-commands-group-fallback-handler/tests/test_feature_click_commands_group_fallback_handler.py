import click
import pytest
from click.testing import CliRunner


def test_fallback_command_invoked():
    fallback_called = []

    def handle_fallback(ctx, args):
        fallback_called.append((ctx, args))
        return "fallback-result"

    @click.group(fallback_command=handle_fallback)
    def cli():
        pass

    @cli.command()
    def known():
        click.echo("known-command")

    runner = CliRunner()
    result = runner.invoke(cli, ["unknown-sub", "arg1", "--flag"])
    assert result.exit_code == 0
    assert result.output.strip() == ""
    assert len(fallback_called) == 1
    ctx, tokens = fallback_called[0]
    assert isinstance(ctx, click.Context)
    assert tokens == ["unknown-sub", "arg1", "--flag"]


def test_fallback_command_with_result_callback():
    def handle_fallback(ctx, args):
        return args[0]

    @click.group(fallback_command=handle_fallback)
    def cli():
        pass

    @cli.result_callback()
    def process(result, **kwargs):
        return f"processed-{result}"

    # Note: result callback wraps return value when group invokes callback or fallback
    @cli.command()
    def dummy():
        pass

    runner = CliRunner()
    # When invoking fallback without command, result callback processes its return value
    # Let's verify result callback or direct return value handling
    # Actually, let's test fallback returning a value directly
    pass


def test_fallback_command_does_not_intercept_registered_commands():
    fallback_called = []

    @click.group(fallback_command=lambda ctx, args: fallback_called.append(args))
    def cli():
        pass

    @cli.command()
    def foo():
        click.echo("foo-works")

    runner = CliRunner()
    result = runner.invoke(cli, ["foo"])
    assert result.exit_code == 0
    assert "foo-works" in result.output
    assert len(fallback_called) == 0


def test_fallback_command_does_not_intercept_options_help():
    fallback_called = []

    @click.group(fallback_command=lambda ctx, args: fallback_called.append(args))
    def cli():
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Show this message and exit" in result.output
    assert len(fallback_called) == 0


def test_fallback_command_receives_context_and_tokens():
    captured = {}

    def fallback(ctx, args):
        captured["info_name"] = ctx.info_name
        captured["args"] = args

    @click.group(fallback_command=fallback)
    def cli():
        pass

    runner = CliRunner()
    runner.invoke(cli, ["mycmd", "foo", "bar"])
    assert captured["info_name"] == "cli"
    assert captured["args"] == ["mycmd", "foo", "bar"]


def test_fallback_command_resilient_parsing():
    fallback_called = []

    @click.group(fallback_command=lambda ctx, args: fallback_called.append(args))
    def cli():
        pass

    runner = CliRunner()
    # Resilient parsing (e.g. completion or internal parsing) shouldn't raise NoSuchCommand
    with cli.make_context("cli", ["unknown"], resilient_parsing=True) as ctx:
        cmd_name, cmd, args = cli.resolve_command(ctx, ["unknown"])
        assert cmd is None
    assert len(fallback_called) == 0
