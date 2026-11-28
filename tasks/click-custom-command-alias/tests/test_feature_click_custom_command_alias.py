import click
import pytest
from click.testing import CliRunner


def test_command_alias_execution():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st", "stat"])
    def status():
        click.echo("Status OK")

    runner = CliRunner()
    result = runner.invoke(cli, ["st"])
    assert result.exit_code == 0
    assert "Status OK" in result.output

    result2 = runner.invoke(cli, ["stat"])
    assert result2.exit_code == 0
    assert "Status OK" in result2.output

    result3 = runner.invoke(cli, ["status"])
    assert result3.exit_code == 0
    assert "Status OK" in result3.output


def test_group_alias_execution():
    @click.group()
    def cli():
        pass

    @cli.group(aliases=["sub-alias", "sa"])
    def sub():
        pass

    @sub.command()
    def hello():
        click.echo("Hello from sub")

    runner = CliRunner()
    result = runner.invoke(cli, ["sa", "hello"])
    assert result.exit_code == 0
    assert "Hello from sub" in result.output


def test_alias_collision_raises_value_error():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["run"])
    def start():
        pass

    with pytest.raises(ValueError, match="already registered"):
        @cli.command(aliases=["start"])
        def other():
            pass


def test_alias_collision_with_command_name():
    @click.group()
    def cli():
        pass

    @cli.command()
    def foo():
        pass

    with pytest.raises(ValueError, match="already registered"):
        cli.add_command(click.Command("bar"), aliases=["foo"])


def test_alias_invoked_subcommand_context():
    invoked_names = []

    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st"])
    @click.pass_context
    def status(ctx):
        invoked_names.append(ctx.invoked_subcommand)

    runner = CliRunner()
    runner.invoke(cli, ["st"])
    assert invoked_names == ["st"]


def test_shell_complete_includes_aliases():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st", "stat"])
    def status():
        pass

    completions = cli.shell_complete(click.Context(cli), "st")
    completion_values = [item.value for item in completions]
    assert "st" in completion_values
    assert "stat" in completion_values
    assert "status" in completion_values


def test_help_does_not_list_aliases_as_separate_commands():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st"])
    def status():
        """Show status."""
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "status" in result.output
    # Aliases shouldn't have their own separate row in the commands DL
    assert "st" not in result.output.split("Commands:\n")[1]
