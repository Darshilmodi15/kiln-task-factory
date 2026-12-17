import click
import pytest
from click.exceptions import BadArgumentUsage


def test_positional_validator_success():
    """Test that a validator returning True allows processing to continue."""
    
    def always_valid(args):
        return True

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(always_valid, "Always valid")
    
    # This should succeed
    opts, args, order = parser.parse_args(['a', 'b', 'c'])
    assert 'items' in opts


def test_positional_validator_failure():
    """Test that a validator returning False raises BadArgumentUsage."""
    
    def always_invalid(args):
        return False

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(always_invalid, "Always invalid")
    
    # This should fail
    with pytest.raises(BadArgumentUsage) as exc_info:
        parser.parse_args(['a', 'b', 'c'])
    
    assert str(exc_info.value) == "Always invalid"


def test_empty_arguments_validation():
    """Test that validators receive empty argument list when no args provided."""
    
    def check_empty(args):
        return len(args) == 0

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(check_empty, "Should be empty")
    
    # This should succeed with no arguments
    opts, args, order = parser.parse_args([])
    assert 'items' in opts


def test_multiple_validators_all_pass():
    """Test that multiple validators all passing allows processing."""
    
    def validate_length(args):
        return len(args) >= 2
    
    def validate_even(args):
        return len(args) % 2 == 0

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(validate_length, "Need at least 2 args")
    parser.add_positional_validator(validate_even, "Need even number of args")
    
    # This should succeed - 4 args meets both criteria
    opts, args, order = parser.parse_args(['a', 'b', 'c', 'd'])
    assert 'items' in opts


def test_multiple_validators_first_failure_stops():
    """Test that first validator failure stops processing."""
    
    def validate_length(args):
        return len(args) >= 2
    
    def validate_even(args):
        return len(args) % 2 == 0

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(validate_length, "Need at least 2 args")
    parser.add_positional_validator(validate_even, "Need even number of args")
    
    # This should fail on the second validator - 3 args is odd
    with pytest.raises(BadArgumentUsage) as exc_info:
        parser.parse_args(['a', 'b', 'c'])
    
    assert str(exc_info.value) == "Need even number of args"


def test_positional_validator_exception_propagation():
    """Test that exceptions raised by validators are propagated."""
    
    def validator_raises_exception(args):
        raise ValueError("Custom validation error")

    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(validator_raises_exception, "Should not see this")
    
    # This should raise the original exception
    with pytest.raises(ValueError) as exc_info:
        parser.parse_args(['a', 'b', 'c'])
    
    assert str(exc_info.value) == "Custom validation error"


def test_no_validators_backwards_compatibility():
    """Test that parsers without validators work as before."""
    
    @click.command()
    @click.argument('items', nargs=-1)
    def cmd(items):
        return items

    parser = cmd.make_parser(None)
    # No validators added - should work exactly as before
    
    opts, args, order = parser.parse_args(['a', 'b', 'c'])
    assert opts['items'] == ('a', 'b', 'c')


def test_mixed_options_and_arguments_with_validation():
    """Test validators work correctly with options present."""
    
    def validate_args_count(args):
        return len(args) == 2

    @click.command()
    @click.option('--verbose', is_flag=True)
    @click.argument('items', nargs=-1)
    def cmd(verbose, items):
        return verbose, items

    parser = cmd.make_parser(None)
    parser.add_positional_validator(validate_args_count, "Need exactly 2 args")
    
    # This should succeed
    opts, args, order = parser.parse_args(['--verbose', 'item1', 'item2'])
    assert opts['verbose'] is True
    assert opts['items'] == ('item1', 'item2')
    
    # This should fail
    with pytest.raises(BadArgumentUsage) as exc_info:
        parser.parse_args(['--verbose', 'item1'])
    
    assert str(exc_info.value) == "Need exactly 2 args"
