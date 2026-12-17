import click
import pytest


def test_click_exception_format_message_default():
    """Test that format_message with no args returns original message (backward compatibility)."""
    exc = click.ClickException("Test message")
    assert exc.format_message() == "Test message"


def test_click_exception_format_message_text():
    """Test that format_message with 'text' format returns original message."""
    exc = click.ClickException("Test message")
    assert exc.format_message('text') == "Test message"


def test_click_exception_format_message_json():
    """Test that format_message with 'json' format returns proper JSON."""
    exc = click.ClickException("Test message")
    result = exc.format_message('json')
    
    import json
    data = json.loads(result)
    assert data["error_type"] == "ClickException"
    assert data["message"] == "Test message"
    assert data["exit_code"] == 1


def test_click_exception_format_message_xml():
    """Test that format_message with 'xml' format returns proper XML."""
    exc = click.ClickException("Test message")
    result = exc.format_message('xml')
    
    assert result.startswith("<error>")
    assert result.endswith("</error>")
    assert "<type>ClickException</type>" in result
    assert "<message>Test message</message>" in result
    assert "<exit_code>1</exit_code>" in result


def test_click_exception_format_message_invalid_fallback():
    """Test that invalid format falls back to text format."""
    exc = click.ClickException("Test message")
    assert exc.format_message('yaml') == "Test message"
    assert exc.format_message('unknown') == "Test message"


def test_click_exception_format_message_unicode():
    """Test that Unicode characters are preserved in all formats."""
    message = "Tëst mëssägë with üñicödé"
    exc = click.ClickException(message)
    
    # Text format
    assert exc.format_message('text') == message
    
    # JSON format
    result = exc.format_message('json')
    import json
    data = json.loads(result)
    assert data["message"] == message
    
    # XML format
    result = exc.format_message('xml')
    assert "Tëst mëssägë with üñicödé" in result


def test_click_exception_format_message_special_chars():
    """Test that special characters are properly escaped in XML format."""
    message = "Message with <tag> & 'quotes'"
    exc = click.ClickException(message)
    
    result = exc.format_message('xml')
    assert "<message>Message with &lt;tag&gt; &amp; 'quotes'</message>" in result


def test_click_exception_subclass_format_message():
    """Test that subclasses work correctly with structured formats."""
    exc = click.UsageError("Usage error occurred")
    result = exc.format_message('json')
    
    import json
    data = json.loads(result)
    assert data["error_type"] == "UsageError"
    assert data["message"] == "Usage error occurred"
    assert data["exit_code"] == 2
