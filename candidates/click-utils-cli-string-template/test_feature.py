import click
import pytest


def test_template_cli_string_basic_positional():
    """Test basic positional argument substitution."""
    from click.utils import template_cli_string
    
    result = template_cli_string("Hello {}", "World")
    assert result == "Hello World"


def test_template_cli_string_basic_keyword():
    """Test basic keyword argument substitution."""
    from click.utils import template_cli_string
    
    result = template_cli_string("Hello {name}", name="Alice")
    assert result == "Hello Alice"


def test_template_cli_string_mixed_placeholders():
    """Test mixing positional and keyword placeholders."""
    from click.utils import template_cli_string
    
    result = template_cli_string("{} loves {food}", "Alice", food="pizza")
    assert result == "Alice loves pizza"


def test_template_cli_string_escape_braces():
    """Test escaping literal braces with double braces."""
    from click.utils import template_cli_string
    
    result = template_cli_string("{{hello}} {} {{world}}", "there")
    assert result == "{hello} there {world}"


def test_template_cli_string_none_values():
    """Test handling None values in arguments."""
    from click.utils import template_cli_string
    
    result = template_cli_string("{a} and {b}", a=None, b="value")
    assert result == "None and value"


def test_template_cli_string_empty_template():
    """Test empty template string."""
    from click.utils import template_cli_string
    
    result = template_cli_string("")
    assert result == ""


def test_template_cli_string_no_placeholders():
    """Test template with no placeholders but with arguments."""
    from click.utils import template_cli_string
    
    result = template_cli_string("Hello World", "ignored", name="ignored")
    assert result == "Hello World"


def test_template_cli_string_complex_formatting():
    """Test complex formatting with multiple placeholders and types."""
    from click.utils import template_cli_string
    
    result = template_cli_string(
        "User {name} (ID: {}) has {} items and status {status}",
        123,
        5,
        name="Alice",
        status=True
    )
    assert result == "User Alice (ID: 123) has 5 items and status True"
