import click
import pytest
from click.testing import CliRunner


def test_shell_complete_invalid_match_type():
    from click.shell_completion import ShellComplete

    @click.command()
    def cli():
        pass

    with pytest.raises(ValueError, match="Invalid match_type"):
        ShellComplete(cli, {}, "cli", "COMP_VAR", match_type="invalid")


def test_shell_complete_prefix_matching():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def status():
        pass

    @cli.command()
    def start():
        pass

    @cli.command()
    def stop():
        pass

    comp = ShellComplete(cli, {}, "cli", "COMP_VAR", match_type="prefix")
    completions = comp.get_completions([], "st")
    values = [item.value for item in completions]
    assert "status" in values
    assert "start" in values
    assert "stop" in values


def test_shell_complete_substring_matching():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def status():
        pass

    @cli.command()
    def restart():
        pass

    @cli.command()
    def stop():
        pass

    comp = ShellComplete(cli, {}, "cli", "COMP_VAR", match_type="substring")
    completions = comp.get_completions([], "art")
    values = [item.value for item in completions]
    assert "start" in values
    assert "restart" in values
    assert "status" not in values


def test_shell_complete_exact_matching():
    from click.shell_completion import ShellComplete

    @click.group()
    def cli():
        pass

    @cli.command()
    def status():
        pass

    @cli.command()
    def start():
        pass

    comp = ShellComplete(cli, {}, "cli", "COMP_VAR", match_type="exact")
    completions = comp.get_completions([], "status")
    values = [item.value for item in completions]
    assert values == ["status"]

    completions_partial = comp.get_completions([], "stat")
    assert len(completions_partial) == 0


def test_shell_complete_match_type_option_values():
    from click.shell_completion import ShellComplete

    @click.command()
    @click.option("--output", type=click.Choice(["json", "yaml", "xml"]))
    def cli(output):
        pass

    comp = ShellComplete(cli, {}, "cli", "COMP_VAR", match_type="substring")
    completions = comp.get_completions(["--output"], "am")
    values = [item.value for item in completions]
    assert values == ["yaml"]
