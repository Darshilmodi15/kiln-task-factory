import click
import pytest
from click.testing import CliRunner


def test_defer_cleanup_lifo_order():
    executed = []

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.defer_cleanup(executed.append, "first")
        ctx.defer_cleanup(executed.append, "second")
        ctx.defer_cleanup(executed.append, "third")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed == ["third", "second", "first"]


def test_defer_cleanup_args_kwargs_recording():
    captured = {}

    def cleanup_fn(a, b=None):
        captured["a"] = a
        captured["b"] = b

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.defer_cleanup(cleanup_fn, "hello", b="world")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert captured == {"a": "hello", "b": "world"}


def test_defer_cleanup_runs_on_exception():
    executed = []

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.defer_cleanup(executed.append, "cleanup")
        raise ValueError("boom")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert executed == ["cleanup"]


def test_defer_cleanup_exception_does_not_prevent_others():
    executed = []

    def bad_cleanup():
        executed.append("bad")
        raise RuntimeError("fail")

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.defer_cleanup(executed.append, "third")
        ctx.defer_cleanup(bad_cleanup)
        ctx.defer_cleanup(executed.append, "first")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert executed == ["first", "bad", "third"]


def test_defer_cleanup_direct_context_manager():
    executed = []

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.defer_cleanup(executed.append, "ctx_cleanup")
        executed.append("inside")

    ctx = click.Context(cli)
    with pytest.raises(SystemExit):
        with ctx:
            ctx.invoke(cli)
            raise SystemExit(0)

    assert executed == ["inside", "ctx_cleanup"]
