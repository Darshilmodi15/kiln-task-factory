import click
import pytest
from click.testing import CliRunner


def test_group_callback_order_default_before():
    order = []

    @click.group(invoke_without_command=True)
    def cli():
        order.append("group")

    @cli.command()
    def sub():
        order.append("sub")

    runner = CliRunner()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert order == ["group", "sub"]


def test_group_callback_order_after():
    order = []

    @click.group(invoke_without_command=True, invoke_without_command_order="after")
    def cli():
        order.append("group")

    @cli.command()
    def sub():
        order.append("sub")

    runner = CliRunner()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert order == ["sub", "group"]


def test_group_callback_order_after_without_command():
    order = []

    @click.group(invoke_without_command=True, invoke_without_command_order="after")
    def cli():
        order.append("group")
        return 42

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert order == ["group"]


def test_group_callback_order_invalid():
    with pytest.raises(ValueError, match="invoke_without_command_order must be 'before' or 'after'"):
        @click.group(invoke_without_command=True, invoke_without_command_order="invalid")
        def cli():
            pass


def test_group_decorator_accepts_order():
    @click.group(invoke_without_command_order="after")
    def cli():
        pass

    assert cli.invoke_without_command_order == "after"


def test_chain_group_callback_order_after():
    order = []

    @click.group(chain=True, invoke_without_command=True, invoke_without_command_order="after")
    def cli():
        order.append("group")

    @cli.command()
    def sub1():
        order.append("sub1")

    @cli.command()
    def sub2():
        order.append("sub2")

    runner = CliRunner()
    result = runner.invoke(cli, ["sub1", "sub2"])
    assert result.exit_code == 0
    assert order == ["sub1", "sub2", "group"]
