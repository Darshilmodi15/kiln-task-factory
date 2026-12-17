import click
import pytest
from click.testing import CliRunner


def test_before_command_single_hook():
    """Test that a single before hook executes before the command."""
    executed_order = []
    
    @click.command()
    @click.before_command(lambda ctx: executed_order.append("before"))
    def cli():
        executed_order.append("command")
        return "result"
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed_order == ["before", "command"]


def test_after_command_single_hook():
    """Test that a single after hook executes after the command with result."""
    executed_order = []
    received_result = []
    
    @click.command()
    @click.after_command(lambda ctx, result: (executed_order.append("after"), received_result.append(result)))
    def cli():
        executed_order.append("command")
        return "success"
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed_order == ["command", "after"]
    assert received_result == ["success"]


def test_multiple_before_hooks_order():
    """Test that multiple before hooks execute in decoration order."""
    executed_order = []
    
    @click.command()
    @click.before_command(lambda ctx: executed_order.append("before1"))
    @click.before_command(lambda ctx: executed_order.append("before2"))
    @click.before_command(lambda ctx: executed_order.append("before3"))
    def cli():
        executed_order.append("command")
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed_order == ["before1", "before2", "before3", "command"]


def test_multiple_after_hooks_reverse_order():
    """Test that multiple after hooks execute in reverse decoration order."""
    executed_order = []
    
    @click.command()
    @click.after_command(lambda ctx, result: executed_order.append("after1"))
    @click.after_command(lambda ctx, result: executed_order.append("after2"))
    @click.after_command(lambda ctx, result: executed_order.append("after3"))
    def cli():
        executed_order.append("command")
        return "result"
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed_order == ["command", "after3", "after2", "after1"]


def test_before_hook_exception_stops_command():
    """Test that exceptions in before hooks prevent command execution."""
    executed_order = []
    
    @click.command()
    @click.before_command(lambda ctx: (_ for _ in ()).throw(RuntimeError("hook failed")).__next__())
    @click.before_command(lambda ctx: executed_order.append("before2"))
    def cli():
        executed_order.append("command")
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert "hook failed" in result.output or result.exception is not None
    assert executed_order == ["before2"]  # Second hook ran, first hook failed


def test_after_hook_exception_overrides_success():
    """Test that exceptions in after hooks override successful command completion."""
    @click.command()
    @click.after_command(lambda ctx, result: (_ for _ in ()).throw(RuntimeError("after hook failed")).__next__())
    def cli():
        return "success"
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert "after hook failed" in result.output or result.exception is not None


def test_before_and_after_hooks_combined():
    """Test that before and after hooks work together correctly."""
    executed_order = []
    
    @click.command()
    @click.before_command(lambda ctx: executed_order.append("before1"))
    @click.before_command(lambda ctx: executed_order.append("before2"))
    @click.after_command(lambda ctx, result: executed_order.append("after1"))
    @click.after_command(lambda ctx, result: executed_order.append("after2"))
    def cli():
        executed_order.append("command")
        return "result"
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert executed_order == ["before1", "before2", "command", "after2", "after1"]


def test_hooks_with_group_commands():
    """Test that hooks work with grouped commands."""
    executed_order = []
    
    @click.group()
    def cli():
        pass
    
    @cli.command()
    @click.before_command(lambda ctx: executed_order.append("before"))
    @click.after_command(lambda ctx, result: executed_order.append("after"))
    def subcmd():
        executed_order.append("command")
        return "sub-result"
    
    runner = CliRunner()
    result = runner.invoke(cli, ['subcmd'])
    assert result.exit_code == 0
    assert executed_order == ["before", "command", "after"]
