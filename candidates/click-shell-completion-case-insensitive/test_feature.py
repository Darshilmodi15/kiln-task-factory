import click
import pytest
from click.testing import CliRunner


def test_shell_complete_case_insensitive_basic():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def FooBar():
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=True)
    completions = comp.get_completions([], "foob")
    assert len(completions) == 1
    assert completions[0].value == "FooBar"


def test_shell_complete_case_insensitive_prioritization():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def run():
        pass

    @cli.command()
    def RunFast():
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=True)
    completions = comp.get_completions([], "run")
    assert len(completions) == 2
    assert completions[0].value == "run"
    assert completions[1].value == "RunFast"


def test_shell_complete_case_insensitive_choices():
    from click.shell_completion import ShellComplete

    @click.command()
    @click.option("--mode", type=click.Choice(["Debug", "Release", "relWithDebInfo"]))
    def cli(mode):
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=True)
    completions = comp.get_completions(["--mode"], "rel")
    values = [item.value for item in completions]
    assert "Release" in values
    assert "relWithDebInfo" in values


def test_shell_complete_case_insensitive_custom_completer():
    from click.shell_completion import ShellComplete

    def custom_complete(ctx, param, incomplete):
        return ["Alpha", "beta", "Gamma"]

    @click.command()
    @click.option("--item", autocompletion=custom_complete)
    def cli(item):
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=True)
    completions = comp.get_completions(["--item"], "al")
    assert len(completions) == 1
    assert completions[0].value == "Alpha"


def test_shell_complete_case_insensitive_disabled():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def FooBar():
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=False)
    completions = comp.get_completions([], "foob")
    assert len(completions) == 0


def test_shell_complete_case_insensitive_empty_incomplete():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def FooBar():
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE", case_insensitive=True)
    completions = comp.get_completions([], "")
    assert len(completions) == 1
    assert completions[0].value == "FooBar"
