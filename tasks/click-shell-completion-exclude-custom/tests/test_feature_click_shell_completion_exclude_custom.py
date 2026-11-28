import click
import pytest
from click.shell_completion import ShellComplete, CompletionItem
from click.shell_completion import BashComplete, ZshComplete, FishComplete, PowerShellComplete


def test_shell_complete_exclusion_filter():
    @click.group()
    def cli():
        pass

    @cli.command("public-cmd")
    def public_cmd():
        pass

    @cli.command("secret-cmd")
    def secret_cmd():
        pass

    def filter_secrets(item: CompletionItem) -> bool:
        return not item.value.startswith("secret")

    completer = ShellComplete(
        cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=filter_secrets
    )
    completions = completer.get_completions([], "")
    values = [item.value for item in completions]

    assert "public-cmd" in values
    assert "secret-cmd" not in values


def test_shell_complete_filter_none():
    @click.group()
    def cli():
        pass

    @cli.command("cmd1")
    def cmd1():
        pass

    completer = ShellComplete(cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=None)
    completions = completer.get_completions([], "")
    assert len(completions) > 0


def test_shell_complete_filter_non_boolean_return():
    @click.group()
    def cli():
        pass

    @cli.command("foo")
    def foo():
        pass

    @cli.command("bar")
    def bar():
        pass

    completer = ShellComplete(
        cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=lambda item: 1 if item.value == "foo" else 0
    )
    completions = completer.get_completions([], "")
    values = [item.value for item in completions]

    assert "foo" in values
    assert "bar" not in values


def test_shell_complete_empty_after_filtering():
    @click.group()
    def cli():
        pass

    @cli.command("cmd1")
    def cmd1():
        pass

    completer = ShellComplete(
        cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=lambda item: False
    )
    completions = completer.get_completions([], "")
    assert completions == []


def test_shell_complete_filter_exception():
    @click.group()
    def cli():
        pass

    @cli.command("cmd1")
    def cmd1():
        pass

    def bad_filter(item: CompletionItem) -> bool:
        raise ValueError("filter error")

    completer = ShellComplete(
        cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=bad_filter
    )
    with pytest.raises(ValueError, match="filter error"):
        completer.get_completions([], "")


def test_shell_complete_subclass_inheritance():
    @click.group()
    def cli():
        pass

    @click.command("alpha")
    def alpha():
        pass

    @click.command("beta")
    def beta():
        pass

    cli.add_command(alpha)
    cli.add_command(beta)

    completer = BashComplete(
        cli, {}, "testcli", "TESTCLI_COMPLETE", completion_filter=lambda item: item.value == "alpha"
    )
    completions = completer.get_completions([], "")
    values = [item.value for item in completions]

    assert values == ["alpha"]
