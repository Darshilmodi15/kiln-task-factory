import pytest
import click


def test_split_by_separator_basic():
    """Test basic functionality with custom separator."""
    from click.parser import split_by_separator
    
    # Test with custom separator
    assert split_by_separator("a,b,c", ",") == ["a", "b", "c"]
    
    # Test with semicolon separator
    assert split_by_separator("a;b;c", ";") == ["a", "b", "c"]


def test_split_by_separator_with_whitespace():
    """Test that whitespace around elements is stripped."""
    from click.parser import split_by_separator
    
    # Test with custom separator and whitespace
    assert split_by_separator("a, b, c", ",") == ["a", "b", "c"]
    
    # Test with lots of whitespace
    assert split_by_separator(" a , b , c ", ",") == ["a", "b", "c"]


def test_split_by_separator_no_separator_in_quotes():
    """Test that separators are properly ignored within quotes."""
    from click.parser import split_by_separator
    
    # Separator in double quotes
    assert split_by_separator('a,"b;c";d', ";") == ["a", "b;c", "d"]
    
    # Separator in single quotes
    assert split_by_separator("a,'b,c',d", ",") == ["a", "b,c", "d"]
    
    # Nested quotes (quotes of opposite type inside quotes)
    assert split_by_separator('a,"b\'c\'d",e', ";") == ['a', "b'c'd", 'e']


def test_split_by_separator_escaped_characters():
    """Test that escaped characters are preserved."""
    from click.parser import split_by_separator
    
    # Test escaped quotes
    assert split_by_separator('a,"b\\"c",d', ",") == ['a', 'b"c', 'd']
    
    # Test escaped separators
    assert split_by_separator("a,b\\,c,d", ",") == ['a', 'b,c', 'd']


def test_split_by_separator_consecutive_separators():
    """Test handling of consecutive separators."""
    from click.parser import split_by_separator
    
    # Consecutive commas produce empty strings
    assert split_by_separator("a,,b", ",") == ["a", "", "b"]
    
    # Leading and trailing separators
    assert split_by_separator(",a,b,", ",") == ["", "a", "b", ""]
    
    # Multiple consecutive separators
    assert split_by_separator("a,,,b", ",") == ["a", "", "", "b"]


def test_split_by_separator_empty_input():
    """Test handling of empty input."""
    from click.parser import split_by_separator
    
    # Empty string with comma separator
    assert split_by_separator("", ",") == [""]
    
    # Just whitespace with comma separator
    assert split_by_separator(" ", ",") == [""]
    
    # Multiple spaces with comma separator
    assert split_by_separator("  ", ",") == [""]


def test_split_by_separator_default_space():
    """Test that default space separator works correctly."""
    from click.parser import split_by_separator
    
    # Default behavior with spaces
    assert split_by_separator("a b c") == ["a", "b", "c"]
    
    # Multiple spaces (treated as single separator)
    assert split_by_separator("a  b  c") == ["a", "b", "c"]
    
    # Leading and trailing spaces
    assert split_by_separator(" a b c ") == ["a", "b", "c"]
    
    # Tabs and other whitespace
    assert split_by_separator("a\tb\nc") == ["a", "b", "c"]


def test_split_by_separator_quotes_and_spaces():
    """Test combination of quotes and space separators."""
    from click.parser import split_by_separator
    
    # Quoted strings with spaces
    assert split_by_separator('a "b c" d') == ["a", "b c", "d"]
    
    # Single quotes with spaces
    assert split_by_separator("a 'b c' d") == ["a", "b c", "d"]
    
    # Mixed quotes
    assert split_by_separator('a "b \'c\' d" e') == ["a", "b 'c' d", "e"]
>>>END_EDIT
