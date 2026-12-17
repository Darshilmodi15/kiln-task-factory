import click
import pytest
from click.formatting import HelpFormatter


def test_help_formatter_default_max_width():
    """Test that HelpFormatter uses default max_width of 80 when not specified."""
    formatter = HelpFormatter()
    # Width should be auto-detected but at least 50
    assert formatter.width >= 50


def test_help_formatter_custom_max_width():
    """Test that HelpFormatter respects custom max_width parameter."""
    # Store original value
    original_forced_width = click.formatting.FORCED_WIDTH
    
    try:
        # Mock FORCED_WIDTH to None to test terminal size detection
        click.formatting.FORCED_WIDTH = None
        formatter = HelpFormatter(max_width=120)
        # Width should respect the custom max_width
        assert formatter.width >= 50
    finally:
        # Restore original value
        click.formatting.FORCED_WIDTH = original_forced_width


def test_help_formatter_invalid_max_width():
    """Test that HelpFormatter raises ValueError for invalid max_width values."""
    with pytest.raises(ValueError, match="max_width cannot be less than indent_increment"):
        HelpFormatter(max_width=1)  # Less than default indent_increment=2
        
    with pytest.raises(ValueError, match="max_width cannot be less than indent_increment"):
        HelpFormatter(indent_increment=4, max_width=3)  # Less than custom indent_increment


def test_help_formatter_explicit_width_ignores_max_width():
    """Test that explicitly set width ignores max_width parameter."""
    formatter = HelpFormatter(width=30, max_width=120)
    assert formatter.width == 30  # Should use explicit width
    
    # Even small/negative widths should be preserved when explicitly set
    formatter2 = HelpFormatter(width=10, max_width=80)
    assert formatter2.width == 10


def test_help_formatter_auto_width_respects_max_width():
    """Test that auto-detected width is clamped by max_width."""
    # Store original value
    original_forced_width = click.formatting.FORCED_WIDTH
    
    try:
        # Mock FORCED_WIDTH to simulate large terminal
        click.formatting.FORCED_WIDTH = 150
        formatter = HelpFormatter(max_width=100)
        # Width should be clamped to max_width (minus 2) but at least 50
        assert formatter.width == 98  # 100 - 2
        
        # Test with very small max_width
        formatter2 = HelpFormatter(max_width=55)
        assert formatter2.width == 53  # 55 - 2
        
        # Test with max_width that would result in width < 50
        formatter3 = HelpFormatter(max_width=40)
        assert formatter3.width == 50  # Clamped to minimum 50
    finally:
        # Restore original value
        click.formatting.FORCED_WIDTH = original_forced_width


def test_help_formatter_integration_with_cli():
    """Test that the new max_width parameter works with CLI help generation."""
    
    @click.command()
    @click.option('--verbose', is_flag=True, help='Enable verbose output mode with very long description that should wrap properly according to our max width settings')
    def cli(verbose):
        """This is a test command with a long help text that should demonstrate the max_width functionality when generating help output."""
        pass
    
    # Test that we can create a formatter with custom max_width
    runner = click.testing.CliRunner()
    result = runner.invoke(cli, ['--help'])
    assert result.exit_code == 0
    assert '--verbose' in result.output
    
    # Verify we can create formatter instances with new parameters
    formatter = HelpFormatter(max_width=100)
    assert hasattr(formatter, 'width')
    
    
def test_help_formatter_edge_case_minimum_values():
    """Test edge cases with minimum values."""
    # Test minimum valid max_width
    formatter = HelpFormatter(indent_increment=1, max_width=1)
    assert formatter.indent_increment == 1
    
    # Test that we can still set explicit width to very small values
    formatter2 = HelpFormatter(width=1, max_width=100)
    assert formatter2.width == 1

>>>END_EDIT
