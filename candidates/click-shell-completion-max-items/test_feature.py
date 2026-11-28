import click
import pytest
from click.testing import CliRunner


def test_max_completions_limit_and_truncation():
    from click.shell_completion import BashComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("val", type=click.Choice([f"item{i}" for i in range(10)]))
    def sub(val):
        pass

    comp = BashComplete(cli, {}, "test_cli", "_TEST_COMPLETE")
    completions = comp.get_completions(["sub"], "", max_completions=4)

    assert len(completions) == 4
    assert completions[0].value == "item0"
    assert completions[1].value == "item1"
    assert completions[2].value == "item2"
    assert completions[3].value == "..."
    assert completions[3].help == "Results have been truncated..."


def test_max_completions_exact_count():
    from click.shell_completion import BashComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("val", type=click.Choice(["a", "b"]))
    def sub(val):
        pass

    comp = BashComplete(cli, {}, "test_cli", "_TEST_COMPLETE")
    completions = comp.get_completions(["sub"], "", max_completions=2)

    assert len(completions) == 2
    assert completions[0].value == "a"
    assert completions[1].value == "b"


def test_max_completions_fewer_than_max():
    from click.shell_completion import BashComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("val", type=click.Choice(["a"]))
    def sub(val):
        pass

    comp = BashComplete(cli, {}, "test_cli", "_TEST_COMPLETE")
    completions = comp.get_completions(["sub"], "", max_completions=5)

    assert len(completions) == 1
    assert completions[0].value == "a"


def test_max_completions_single_max():
    from click.shell_completion import BashComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("val", type=click.Choice(["a", "b", "c"]))
    def sub(val):
        pass

    comp = BashComplete(cli, {}, "test_cli", "_TEST_COMPLETE")
    completions = comp.get_completions(["sub"], "", max_completions=1)

    assert len(completions) == 1
    assert completions[0].value == "..."
    assert completions[0].help == "Results have been truncated..."


def test_complete_method_passes_max_completions(monkeypatch):
    from click.shell_completion import BashComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("val", type=click.Choice(["a", "b", "c"]))
    def sub(val):
        pass

    monkeypatch.setenv("_TEST_COMPLETE", "bash_complete")
    monkeypatch.setenv("COMP_WORDS", "test_cli sub ")
    monkeypatch.setenv("COMP_CWORD", "2")

    comp = BashComplete(cli, {}, "test_cli", "_TEST_COMPLETE")
    result = comp.complete(max_completions=2)

    lines = result.splitlines()
    # 2 items, each formatted as type,value (2 lines total)
    assert len(lines) == 2
    assert lines[0] == "plain,a"
    assert lines[1] == "plain,..."
