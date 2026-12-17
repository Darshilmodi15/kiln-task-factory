import click
import pytest
from click.testing import CliRunner


def test_validator_rejects_option_value():
    """Validator returns error message for invalid option value."""
    from click.exceptions import BadOptionUsage

    def validate_positive(param_name, value, param_type):
        if isinstance(value, str) and value.isdigit() and int(value) <= 0:
            return f"{param_name} must be positive"
        return None

    @click.command()
    @click.option("--count")
    def cmd(count):
        click.echo(f"Count: {count}")

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--count", "0"], None)
    parser = ctx._parser
    parser.add_validator(validate_positive)
    with pytest.raises(BadOptionUsage, match="count must be positive"):
        parser.parse_args(["--count", "0"])


def test_validator_allows_valid_option_value():
    """Validator passes for valid option value."""
    def validate_positive(param_name, value, param_type):
        if isinstance(value, str) and value.isdigit() and int(value) <= 0:
            return f"{param_name} must be positive"
        return None

    @click.command()
    @click.option("--count")
    def cmd(count):
        click.echo(f"Count: {count}")

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--count", "5"], None)
    parser = ctx._parser
    parser.add_validator(validate_positive)
    # Should not raise
    opts, largs, order = parser.parse_args(["--count", "5"])
    assert opts["count"] == "5"


def test_validator_rejects_argument_value():
    """Validator returns error message for invalid argument value."""
    from click.exceptions import BadArgumentUsage

    def validate_positive(param_name, value, param_type):
        if isinstance(value, str) and value.isdigit() and int(value) <= 0:
            return f"{param_name} must be positive"
        return None

    @click.command()
    @click.argument("num")
    def cmd(num):
        click.echo(f"Num: {num}")

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["0"], None)
    parser = ctx._parser
    parser.add_validator(validate_positive)
    with pytest.raises(BadArgumentUsage, match="num must be positive"):
        parser.parse_args(["0"])


def test_validator_skips_unset_and_flag_needs_value():
    """Validator does not run for UNSET or FLAG_NEEDS_VALUE sentinels."""
    calls = []

    def record_call(param_name, value, param_type):
        calls.append((param_name, value, param_type))
        return None

    @click.command()
    @click.option("--flag", is_flag=True)
    @click.option("--value", flag_value="yes")
    def cmd(flag, value):
        pass

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--flag"], None)
    parser = ctx._parser
    parser.add_validator(record_call)
    opts, largs, order = parser.parse_args(["--flag"])
    # flag option uses store_const with const=True, value is UNSET
    # value option not present, also UNSET
    assert calls == []  # No validation calls for sentinels


def test_multiple_validators_run_in_order():
    """Multiple validators run in order; first failure stops."""
    from click.exceptions import BadOptionUsage

    calls = []

    def validator1(param_name, value, param_type):
        calls.append(1)
        if value == "reject":
            return "rejected by first"
        return None

    def validator2(param_name, value, param_type):
        calls.append(2)
        return None

    def validator3(param_name, value, param_type):
        calls.append(3)
        if value == "reject":
            return "rejected by third"
        return None

    @click.command()
    @click.option("--data")
    def cmd(data):
        pass

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--data", "reject"], None)
    parser = ctx._parser
    parser.add_validator(validator1)
    parser.add_validator(validator2)
    parser.add_validator(validator3)
    with pytest.raises(BadOptionUsage, match="rejected by first"):
        parser.parse_args(["--data", "reject"])
    assert calls == [1]  # second validator not called


def test_validator_empty_string_message():
    """Validator returning empty string raises with empty message."""
    from click.exceptions import BadOptionUsage

    def empty_msg(param_name, value, param_type):
        return ""

    @click.command()
    @click.option("--x")
    def cmd(x):
        pass

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--x", "any"], None)
    parser = ctx._parser
    parser.add_validator(empty_msg)
    with pytest.raises(BadOptionUsage, match=""):
        parser.parse_args(["--x", "any"])


def test_validator_exception_propagates():
    """Validator raising an exception propagates unchanged."""
    class CustomError(Exception):
        pass

    def raises(param_name, value, param_type):
        raise CustomError("boom")

    @click.command()
    @click.option("--x")
    def cmd(x):
        pass

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["--x", "any"], None)
    parser = ctx._parser
    parser.add_validator(raises)
    with pytest.raises(CustomError, match="boom"):
        parser.parse_args(["--x", "any"])


def test_validator_tuple_value_validates_elements():
    """Validator runs on each element of a tuple value."""
    from click.exceptions import BadArgumentUsage

    calls = []

    def validate_each(param_name, value, param_type):
        calls.append(value)
        if value == "bad":
            return "bad element"
        return None

    @click.command()
    @click.argument("vals", nargs=3)
    def cmd(vals):
        pass

    runner = CliRunner()
    ctx = cmd.make_context(cmd.name, ["good", "bad", "good"], None)
    parser = ctx._parser
    parser.add_validator(validate_each)
    with pytest.raises(BadArgumentUsage, match="bad element"):
        parser.parse_args(["good", "bad", "good"])
    assert calls == ["good", "bad"]  # stops on first bad
