import click
import pytest
from click.testing import CliRunner

def test_group_command_template_basic():
    from click.decorators import Group, option

    decorators = [option("--verbose", is_flag=True)]
    cli = Group(command_decorators=decorators)

    @cli.command()
    @click.argument("name")
    def hello(verbose, name):
        click.echo(f"Hello {name}, verbose={verbose}")

    runner = CliRunner()
    result = runner.invoke(cli, ["hello", "Alice", "--verbose"])
    assert result.exit_code == 0
    assert "Hello Alice, verbose=True" in result.output

def test_group_command_template_decorator_composition():
    from click.decorators import Group, option

    dec1 = option("--env", default="dev")
    dec2 = option("--region", default="us-east-1")
    cli = Group(command_decorators=[dec1, dec2])

    @cli.command()
    def deploy(env, region):
        click.echo(f"Deploying to {env} in {region}")

    runner = CliRunner()
    result = runner.invoke(cli, ["deploy"])
    assert result.exit_code == 0
    assert "Deploying to dev in us-east-1" in result.output

def test_nested_groups_template_inheritance():
    from click.decorators import Group, option

    parent = Group(command_decorators=[option("--global-opt", default="g")])

    @parent.group(command_decorators=[option("--sub-opt", default="s")])
    def sub():
        pass

    @sub.command()
    def run(global_opt, sub_opt):
        click.echo(f"Run: {global_opt}, {sub_opt}")

    runner = CliRunner()
    result = runner.invoke(parent, ["sub", "run"])
    assert result.exit_code == 0
    assert "Run: g, s" in result.output

def test_disable_command_decorators():
    from click.decorators import Group, option

    cli = Group(command_decorators=[option("--verbose", is_flag=True)])

    def disable_dec(f):
        f.__click_disable_command_decorators__ = True
        return f

    @cli.command()
    @disable_dec
    def simple():
        click.echo("simple")

    runner = CliRunner()
    result = runner.invoke(cli, ["simple", "--verbose"])
    assert result.exit_code != 0

def test_group_decorator_helper_syntax():
    @click.group(command_decorators=[click.option("--common-flag", is_flag=True)])
    def cli():
        pass

    @cli.command()
    def testcmd(common_flag):
        click.echo(f"common={common_flag}")

    runner = CliRunner()
    result = runner.invoke(cli, ["testcmd", "--common-flag"])
    assert result.exit_code == 0
    assert "common=True" in result.output

def test_conflicting_parameter_names_handling():
    from click.decorators import Group, option

    cli = Group(command_decorators=[option("--val", default="default1")])

    @cli.command()
    @option("--val", default="default2")
    def custom(val):
        click.echo(f"val={val}")

    runner = CliRunner()
    result = runner.invoke(cli, ["custom", "--val", "override"])
    assert result.exit_code == 0
    assert "val=override" in result.output
