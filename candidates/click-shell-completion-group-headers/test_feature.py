import click
import pytest
from click.testing import CliRunner


def test_completion_item_group_attribute():
    from click.shell_completion import CompletionItem

    item = CompletionItem("test-val", help="some help", group="My Group")
    assert item.value == "test-val"
    assert item.help == "some help"
    assert item.group == "My Group"


def test_zsh_complete_format_with_group():
    from click.shell_completion import CompletionItem, ZshComplete

    comp = ZshComplete(click.Command("test"), {}, "test", "_TEST_COMPLETE")
    item = CompletionItem("my-val", type="plain", help="my help", group="Global Flags")
    formatted = comp.format_completion(item)
    lines = formatted.splitlines()
    assert len(lines) == 4
    assert lines[0] == "plain"
    assert lines[1] == "my-val"
    assert lines[2] == "my help"
    assert lines[3] == "Global Flags"


def test_fish_complete_format_with_group():
    from click.shell_completion import CompletionItem, FishComplete

    comp = FishComplete(click.Command("test"), {}, "test", "_TEST_COMPLETE")
    item = CompletionItem("my-val", type="plain", help="my help", group="Custom Group")
    formatted = comp.format_completion(item)
    assert formatted == "plain,my-val\t[Custom Group] my help"


def test_powershell_complete_format_with_group():
    from click.shell_completion import CompletionItem, PowerShellComplete

    comp = PowerShellComplete(click.Command("test"), {}, "test", "_TEST_COMPLETE")
    item = CompletionItem("my-val", type="plain", help="ps help", group="Admin Options")
    formatted = comp.format_completion(item)
    lines = formatted.splitlines()
    assert len(lines) == 4
    assert lines[0] == "plain"
    assert lines[1] == "my-val"
    assert lines[2] == "ps help"
    assert lines[3] == "Admin Options"


def test_bash_complete_ignores_group():
    from click.shell_completion import BashComplete, CompletionItem

    comp = BashComplete(click.Command("test"), {}, "test", "_TEST_COMPLETE")
    item = CompletionItem("my-val", type="plain", help="bash help", group="Ignored Group")
    formatted = comp.format_completion(item)
    assert formatted == "plain,my-val"


def test_shell_complete_cli_integration_group():
    @click.group()
    def cli():
        pass

    @cli.command(help="Database backup")
    def backup():
        pass

    from click.shell_completion import ZshComplete

    comp = ZshComplete(cli, {}, "myapp", "_MYAPP_COMPLETE")
    # Simulate resolving and getting completions for command group
    completions = comp.get_completions([], "")
    # Attach a custom group to test integration
    for item in completions:
        if item.value == "backup":
            item.group = "Subcommands"

    formatted = [comp.format_completion(item) for item in completions if item.value == "backup"]
    assert len(formatted) == 1
    lines = formatted[0].splitlines()
    assert lines[3] == "Subcommands"
