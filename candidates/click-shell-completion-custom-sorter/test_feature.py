import click
import pytest
from click.testing import CliRunner


def test_sort_completions_default_order_override():
    from click.shell_completion import ShellComplete, CompletionItem

    class DummyComplete(ShellComplete):
        name = "dummy"
        source_template = ""

        def get_completion_args(self):
            return [], ""

        def get_completions(self, args, incomplete):
            return [CompletionItem("gamma"), CompletionItem("beta"), CompletionItem("alpha")]

        def format_completion(self, item):
            return item.value

    cli = click.Group()
    comp = DummyComplete(cli, {}, "prog", "_COMP")
    result = comp.complete()
    assert result == "gamma\nbeta\nalpha"


def test_custom_sorter_hook_reordering():
    from click.shell_completion import ShellComplete, CompletionItem

    class SortedComplete(ShellComplete):
        name = "sorted"
        source_template = ""

        def get_completion_args(self):
            return [], "al"

        def get_completions(self, args, incomplete):
            return [
                CompletionItem("zebra"),
                CompletionItem("alpha"),
                CompletionItem("altitude"),
            ]

        def sort_completions(self, completions, incomplete):
            return sorted(completions, key=lambda x: x.value)

        def format_completion(self, item):
            return item.value

    cli = click.Group()
    comp = SortedComplete(cli, {}, "prog", "_COMP")
    result = comp.complete()
    assert result == "alpha\naltitude\nzebra"


def test_sort_completions_empty_list():
    from click.shell_completion import ShellComplete, CompletionItem

    class EmptyComplete(ShellComplete):
        name = "empty"
        source_template = ""

        def get_completion_args(self):
            return [], ""

        def get_completions(self, args, incomplete):
            return []

        def sort_completions(self, completions, incomplete):
            return sorted(completions, key=lambda x: x.value)

        def format_completion(self, item):
            return item.value

    cli = click.Group()
    comp = EmptyComplete(cli, {}, "prog", "_COMP")
    result = comp.complete()
    assert result == ""


def test_sort_completions_identical_keys_stability():
    from click.shell_completion import ShellComplete, CompletionItem

    class StableComplete(ShellComplete):
        name = "stable"
        source_template = ""

        def get_completion_args(self):
            return [], ""

        def get_completions(self, args, incomplete):
            return [
                CompletionItem("item1", help="b"),
                CompletionItem("item2", help="a"),
                CompletionItem("item3", help="b"),
            ]

        def sort_completions(self, completions, incomplete):
            # Sort by help text, identical help texts should keep original relative order
            return sorted(completions, key=lambda x: x.help)

        def format_completion(self, item):
            return item.value

    cli = click.Group()
    comp = StableComplete(cli, {}, "prog", "_COMP")
    result = comp.complete()
    # "item2" has help "a", items 1 and 3 have help "b"
    assert result == "item2\nitem1\nitem3"


def test_sort_completions_exception_propagation():
    from click.shell_completion import ShellComplete, CompletionItem

    class ErrorComplete(ShellComplete):
        name = "error"
        source_template = ""

        def get_completion_args(self):
            return [], ""

        def get_completions(self, args, incomplete):
            return [CompletionItem("test")]

        def sort_completions(self, completions, incomplete):
            raise RuntimeError("sorting failed")

        def format_completion(self, item):
            return item.value

    cli = click.Group()
    comp = ErrorComplete(cli, {}, "prog", "_COMP")
    with pytest.raises(RuntimeError, match="sorting failed"):
        comp.complete()


def test_shell_complete_cli_integration_with_sorter():
    from click.shell_completion import ShellComplete, CompletionItem

    @click.group()
    def cli():
        pass

    class CLIIntegrationComplete(ShellComplete):
        name = "cli_integ"
        source_template = "echo %(complete_func)s"

        def get_completion_args(self):
            return [], "x"

        def get_completions(self, args, incomplete):
            return [CompletionItem("x2"), CompletionItem("x1")]

        def sort_completions(self, completions, incomplete):
            return sorted(completions, key=lambda i: i.value, reverse=True)

        def format_completion(self, item):
            return f"{item.type},{item.value}"

    from click.shell_completion import add_completion_class
    add_completion_class(CLIIntegrationComplete)

    runner = CliRunner()
    result = runner.invoke(cli, env={"CLI_COMPLETE": "cli_integ_complete"})
    # Reverse sorted: x2 then x1
    assert "plain,x2\nplain,x1" in result.output
