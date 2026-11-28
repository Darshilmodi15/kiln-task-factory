import click
import pytest
from click.testing import CliRunner


def test_command_decorator_deprecated_bool():
    @click.command(deprecated=True)
    def my_cmd():
        """Command help."""
        pass

    assert my_cmd.deprecated is True
    runner = CliRunner()
    result = runner.invoke(my_cmd, ["--help"])
    assert result.exit_code == 0
    assert "(DEPRECATED)" in result.output


def test_command_decorator_deprecated_string():
    @click.command(deprecated="Use new-cmd instead.")
    def my_cmd():
        """Command help."""
        pass

    assert my_cmd.deprecated == "Use new-cmd instead."
    runner = CliRunner()
    result = runner.invoke(my_cmd, ["--help"])
    assert result.exit_code == 0
    assert "Use new-cmd instead." in result.output


def test_command_decorator_deprecated_no_parens():
    @click.command(deprecated=True)
    def my_cmd_noparens():
        """Command help."""
        pass

    assert my_cmd_noparens.deprecated is True


def test_group_decorator_deprecated_bool():
    @click.group(deprecated=True)
    def my_group():
        """Group help."""
        pass

    assert my_group.deprecated is True
    runner = CliRunner()
    result = runner.invoke(my_group, ["--help"])
    assert result.exit_code == 0
    assert "(DEPRECATED)" in result.output


def test_group_decorator_deprecated_string():
    @click.group(deprecated="Use new-group instead.")
    def my_group():
        """Group help."""
        pass

    assert my_group.deprecated == "Use new-group instead."
    runner = CliRunner()
    result = runner.invoke(my_group, ["--help"])
    assert result.exit_code == 0
    assert "Use new-group instead." in result.output


def test_group_decorator_deprecated_no_parens():
    @click.group(deprecated=True)
    def my_group_noparens():
        """Group help."""
        pass

    assert my_group_noparens.deprecated is True
