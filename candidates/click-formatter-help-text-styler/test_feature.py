import click
import pytest


def test_help_formatter_with_styles():
    """Test HelpFormatter with custom styles applies styling correctly."""
    
    def red(text):
        return f"[RED]{text}[/RED]"
    
    def bold(text):
        return f"[BOLD]{text}[/BOLD]"
    
    formatter = click.HelpFormatter(styles={"error": red, "heading": bold})
    formatter.write_styled_text("This is an error", "error")
    formatter.write_styled_text("This is a heading", "heading")
    
    result = formatter.getvalue()
    assert "[RED]This is an error[/RED]" in result
    assert "[BOLD]This is a heading[/BOLD]" in result


def test_help_formatter_unknown_style_fallback():
    """Test that unknown styles fall back to plain text."""
    
    def red(text):
        return f"[RED]{text}[/BOLD]"
    
    formatter = click.HelpFormatter(styles={"error": red})
    formatter.write_styled_text("Plain text", "unknown_style")
    
    result = formatter.getvalue()
    assert "Plain text" in result
    assert "[RED]" not in result


def test_help_formatter_no_styles():
    """Test that formatter works with no styles dict."""
    
    formatter = click.HelpFormatter()  # No styles provided
    formatter.write_styled_text("Plain text", "any_style")
    
    result = formatter.getvalue()
    assert result == "Plain text"


def test_help_formatter_empty_styles():
    """Test that formatter works with empty styles dict."""
    
    formatter = click.HelpFormatter(styles={})  # Empty styles
    formatter.write_styled_text("Plain text", "any_style")
    
    result = formatter.getvalue()
    assert result == "Plain text"


def test_help_formatter_multiline_text():
    """Test styling of multi-line text."""
    
    def blue(text):
        return f"[BLUE]{text}[/BLUE]"
    
    formatter = click.HelpFormatter(styles={"info": blue})
    formatter.write_styled_text("Line 1\nLine 2\nLine 3", "info")
    
    result = formatter.getvalue()
    assert "[BLUE]Line 1[/BLUE]" in result
    assert "[BLUE]Line 2[/BLUE]" in result
    assert "[BLUE]Line 3[/BLUE]" in result


def test_help_formatter_indented_styled_text():
    """Test that styled text respects current indentation."""
    
    def green(text):
        return f"[GREEN]{text}[/GREEN]"
    
    formatter = click.HelpFormatter(styles={"success": green})
    formatter.indent()
    formatter.write_styled_text("Indented styled text", "success")
    
    result = formatter.getvalue()
    assert "  [GREEN]Indented styled text[/GREEN]" in result  # 2 spaces from indent


def test_help_formatter_empty_text():
    """Test that empty text results in no output."""
    
    def purple(text):
        return f"[PURPLE]{text}[/PURPLE]"
    
    formatter = click.HelpFormatter(styles={"decorative": purple})
    formatter.write_styled_text("", "decorative")
    
    result = formatter.getvalue()
    assert result == ""


def test_help_formatter_multiline_with_indentation():
    """Test multi-line styled text with indentation preserves structure."""
    
    def orange(text):
        return f"[ORANGE]{text}[/ORANGE]"
    
    formatter = click.HelpFormatter(styles={"warning": orange})
    formatter.indent()
    formatter.write_styled_text("Warning line 1\nWarning line 2", "warning")
    
    result = formatter.getvalue()
    lines = result.splitlines()
    assert lines[0] == "  [ORANGE]Warning line 1[/ORANGE]"
    assert lines[1] == "  [ORANGE]Warning line 2[/ORANGE]"
