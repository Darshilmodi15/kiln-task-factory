import click
import pytest
from click.testing import CliRunner


def test_click_exception_custom_exit_code():
    """Test that ClickException accepts and uses a custom exit code."""
    
    @click.command()
    def cli():
        raise click.ClickException("Custom error", exit_code=42)
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 42
    assert "Error: Custom error" in result.output


def test_click_exception_default_exit_code():
    """Test that ClickException still works with default exit code when not specified."""
    
    @click.command()
    def cli():
        raise click.ClickException("Default error")
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert "Error: Default error" in result.output


def test_click_exception_invalid_exit_code_negative():
    """Test that negative exit codes raise ValueError."""
    
    with pytest.raises(ValueError, match="Exit code must be an integer between 0 and 255"):
        click.ClickException("Error", exit_code=-1)


def test_click_exception_invalid_exit_code_too_large():
    """Test that exit codes above 255 raise ValueError."""
    
    with pytest.raises(ValueError, match="Exit code must be an integer between 0 and 255"):
        click.ClickException("Error", exit_code=256)


def test_click_exception_invalid_exit_code_non_integer():
    """Test that non-integer exit codes raise ValueError."""
    
    with pytest.raises(ValueError, match="Exit code must be an integer between 0 and 255"):
        click.ClickException("Error", exit_code="not_a_number")


def test_subclass_with_custom_exit_code():
    """Test that subclasses of ClickException work with custom exit codes."""
    
    class CustomException(click.ClickException):
        exit_code = 10
    
    @click.command()
    def cli():
        raise CustomException("Subclass error", exit_code=20)
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 20
    assert "Error: Subclass error" in result.output


def test_subclass_without_custom_exit_code():
    """Test that subclasses of ClickException use their default exit code."""
    
    class CustomException(click.ClickException):
        exit_code = 15
    
    @click.command()
    def cli():
        raise CustomException("Subclass error")
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 15
    assert "Error: Subclass error" in result.output


def test_usage_error_with_custom_exit_code():
    """Test that UsageError (subclass of ClickException) works with custom exit code."""
    
    @click.command()
    def cli():
        raise click.UsageError("Usage error", ctx=None)
    
    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 2  # Default for UsageError
    
    # Test direct instantiation with custom exit code
    with pytest.raises(click.UsageError) as exc_info:
        raise click.UsageError("Direct usage error", exit_code=50)
    
    assert exc_info.value.exit_code == 50
    assert "Direct usage error" in str(exc_info.value)
