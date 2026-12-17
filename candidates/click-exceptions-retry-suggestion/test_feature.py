import click
import pytest
from click.testing import CliRunner


def test_click_exception_with_suggestion():
    """Test that ClickException shows suggestion when provided."""
    exc = click.ClickException("Something went wrong", "Try turning it off and on again")
    assert exc.suggestion == "Try turning it off and on again"
    
    # Test format_message includes suggestion
    formatted = exc.format_message()
    assert "Something went wrong" in formatted
    assert "Suggestion: Try turning it off and on again" in formatted


def test_click_exception_without_suggestion():
    """Test that ClickException works as before when no suggestion provided."""
    exc = click.ClickException("Something went wrong")
    assert exc.suggestion is None
    
    # Test format_message is just the message
    formatted = exc.format_message()
    assert formatted == "Something went wrong"


def test_click_exception_empty_suggestion():
    """Test that ClickException works as before when suggestion is empty string."""
    exc = click.ClickException("Something went wrong", "")
    assert exc.suggestion == ""
    
    # Test format_message is just the message when suggestion is empty
    formatted = exc.format_message()
    assert formatted == "Something went wrong"


def test_click_exception_show_with_suggestion():
    """Test that ClickException.show outputs suggestion correctly."""
    runner = CliRunner()
    
    @click.command()
    def cli():
        raise click.ClickException("File not found", "Check that the file exists")
    
    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert "Error: File not found" in result.output
    assert "Suggestion: Check that the file exists" in result.output


def test_click_exception_show_without_suggestion():
    """Test that ClickException.show works as before without suggestion."""
    runner = CliRunner()
    
    @click.command()
    def cli():
        raise click.ClickException("File not found")
    
    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert result.output.strip() == "Error: File not found"


def test_bad_parameter_inherits_suggestion():
    """Test that BadParameter inherits suggestion functionality."""
    exc = click.BadParameter("Invalid value", param_hint="--count", suggestion="Use a positive integer")
    assert exc.suggestion == "Use a positive integer"
    
    formatted = exc.format_message()
    assert "Invalid value for '--count'" in formatted
    assert "Suggestion: Use a positive integer" in formatted


def test_usage_error_inherits_suggestion():
    """Test that UsageError inherits suggestion functionality."""
    exc = click.UsageError("Too many arguments", suggestion="Provide fewer arguments")
    assert exc.suggestion == "Provide fewer arguments"
    
    formatted = exc.format_message()
    assert "Too many arguments" in formatted
    assert "Suggestion: Provide fewer arguments" in formatted


def test_file_error_inherits_suggestion():
    """Test that FileError inherits suggestion functionality."""
    exc = click.FileError("nonexistent.txt", "File not found", suggestion="Check the file path")
    assert exc.suggestion == "Check the file path"
    
    formatted = exc.format_message()
    assert "Could not open file" in formatted
    assert "Suggestion: Check the file path" in formatted
>>>END_EDIT
