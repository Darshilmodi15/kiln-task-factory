import click
import pytest
from click.testing import CliRunner


def test_runner_stream_tee_basic():
    @click.command()
    def cli():
        click.echo("Hello from tee")

    buf = io.StringIO()
    runner = CliRunner()
    result = runner.invoke(cli, tee_stream=buf)

    assert result.exit_code == 0
    assert "Hello from tee" in result.output
    assert "Hello from tee" in buf.getvalue()


def test_runner_stream_tee_stderr():
    @click.command()
    def cli():
        click.echo("stderr output", err=True)

    buf = io.StringIO()
    runner = CliRunner()
    result = runner.invoke(cli, tee_stream=buf)

    assert result.exit_code == 0
    assert "stderr output" in result.output
    assert "stderr output" in buf.getvalue()


def test_runner_stream_tee_closed_stream():
    @click.command()
    def cli():
        click.echo("closed test")

    buf = io.StringIO()
    buf.close()
    runner = CliRunner()
    # Should not raise exception even if tee_stream is closed/unwritable
    result = runner.invoke(cli, tee_stream=buf)
    assert result.exit_code == 0
    assert "closed test" in result.output


def test_runner_stream_tee_mixed_stdout_stderr():
    @click.command()
    def cli():
        click.echo("out 1")
        click.echo("err 1", err=True)
        click.echo("out 2")

    buf = io.StringIO()
    runner = CliRunner()
    result = runner.invoke(cli, tee_stream=buf)

    assert result.exit_code == 0
    tee_content = buf.getvalue()
    assert "out 1" in tee_content
    assert "err 1" in tee_content
    assert "out 2" in tee_content
    assert tee_content == result.output


def test_runner_stream_tee_with_args_and_options():
    @click.command()
    @click.option("--name", default="World")
    def cli(name):
        click.echo(f"Hello {name}!")

    buf = io.StringIO()
    runner = CliRunner()
    result = runner.invoke(cli, ["--name", "Click"], tee_stream=buf)

    assert result.exit_code == 0
    assert "Hello Click!" in result.output
    assert "Hello Click!" in buf.getvalue()


def test_runner_stream_tee_exception_handling():
    @click.command()
    def cli():
        click.echo("before error")
        raise RuntimeError("boom")

    buf = io.StringIO()
    runner = CliRunner()
    result = runner.invoke(cli, tee_stream=buf, catch_exceptions=True)

    assert result.exit_code == 1
    assert "before error" in result.output
    assert "before error" in buf.getvalue()


import io
