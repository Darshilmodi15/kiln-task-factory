import click
import pytest
from click.testing import CliRunner


def test_unit_multiplier_basic():
    from click.types import UnitMultiplier, INT

    um = UnitMultiplier({"K": 1024, "M": 1024 * 1024}, base_type=INT)
    assert um.convert("10K", None, None) == 10240
    assert um.convert("2M", None, None) == 2097152
    assert um.convert("500", None, None) == 500


def test_unit_multiplier_float_base():
    from click.types import UnitMultiplier, FLOAT

    um = UnitMultiplier({"k": 1000}, base_type=FLOAT)
    assert um.convert("1.5k", None, None) == 1500.0


def test_unit_multiplier_negative_values():
    from click.types import UnitMultiplier

    um = UnitMultiplier({"K": 1024})
    assert um.convert("-10K", None, None) == -10240


def test_unit_multiplier_invalid_suffix():
    from click.types import UnitMultiplier
    from click.exceptions import BadParameter

    um = UnitMultiplier({"K": 1024})
    with pytest.raises(BadParameter):
        um.convert("10X", None, None)


def test_unit_multiplier_invalid_number():
    from click.types import UnitMultiplier
    from click.exceptions import BadParameter

    um = UnitMultiplier({"K": 1024})
    with pytest.raises(BadParameter):
        um.convert("abcK", None, None)


def test_unit_multiplier_integration_cli():
    from click.types import UnitMultiplier

    @click.command()
    @click.option("--size", type=UnitMultiplier({"KB": 1024, "MB": 1024 * 1024}))
    def cli(size):
        click.echo(f"SIZE: {size}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--size", "5MB"])
    assert result.exit_code == 0
    assert "SIZE: 5242880" in result.output

    result_invalid = runner.invoke(cli, ["--size", "10GB"])
    assert result_invalid.exit_code != 0
