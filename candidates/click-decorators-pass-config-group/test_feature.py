import click
import pytest
from click.testing import CliRunner


def test_pass_config_happy_path():
    from click import pass_config

    class Config:
        def __init__(self):
            self.value = "test_val"

    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.obj = Config()

    @cli.command()
    @pass_config
    def sub(config):
        click.echo(f"Config value: {config.value}")

    runner = CliRunner()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert "Config value: test_val" in result.output


def test_pass_config_missing_parent():
    from click import pass_config

    @click.command()
    @pass_config
    def standalone(config):
        pass

    runner = CliRunner()
    result = runner.invoke(standalone, [])
    assert result.exit_code != 0
    assert "RuntimeError" in result.output or isinstance(result.exception, RuntimeError)


def test_pass_config_nested_groups():
    from click import pass_config

    class AppConfig:
        def __init__(self, name):
            self.name = name

    @click.group()
    @click.pass_context
    def root(ctx):
        ctx.obj = AppConfig("root")

    @root.group()
    @click.pass_context
    def subg(ctx):
        ctx.obj = AppConfig("subg")

    @subg.command()
    @pass_config
    def leaf(config):
        click.echo(f"Config name: {config.name}")

    runner = CliRunner()
    result = runner.invoke(root, ["subg", "leaf"])
    assert result.exit_code == 0
    # Should find subg or root obj
    assert "Config name:" in result.output


def test_pass_config_with_pass_context():
    from click import pass_config

    class Config:
        val = 42

    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.obj = Config()

    @cli.command()
    @click.pass_context
    @pass_config
    def sub(config, ctx):
        click.echo(f"{config.val}-{ctx.info_name}")

    runner = CliRunner()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert "42-sub" in result.output


def test_pass_config_direct_invocation():
    from click import pass_config

    class Config:
        val = 100

    @click.command()
    @pass_config
    def cmd(config):
        click.echo(config.val)

    # Invoking function directly without active context should raise RuntimeError
    with pytest.raises(RuntimeError):
        cmd()


def test_pass_config_none_obj_raises():
    from click import pass_config

    @click.group()
    def cli():
        pass

    @cli.command()
    @pass_config
    def sub(config):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)
