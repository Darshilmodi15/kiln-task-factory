import click
import pytest
from click.testing import CliRunner


def test_param_type_sanitize_direct_call():
    class UpperType(click.ParamType):
        name = "upper"

        def sanitize(self, value, param, ctx):
            if isinstance(value, str):
                return value.upper()
            return value

        def convert(self, value, param, ctx):
            return value

    t = UpperType()
    assert t("hello") == "HELLO"
    assert t(None) is None


def test_param_type_sanitize_stripping_and_parsing():
    class StrippedInt(click.ParamType):
        name = "integer"

        def sanitize(self, value, param, ctx):
            if isinstance(value, str):
                return value.strip()
            return value

        def convert(self, value, param, ctx):
            try:
                return int(value)
            except ValueError:
                self.fail(f"{value!r} is not a valid integer", param, ctx)

    t = StrippedInt()
    assert t("  42  ") == 42


def test_param_type_sanitize_cli_integration():
    class LowerString(click.ParamType):
        name = "lower-string"

        def sanitize(self, value, param, ctx):
            if isinstance(value, str):
                return value.strip().lower()
            return value

        def convert(self, value, param, ctx):
            return str(value)

    @click.command()
    @click.option("--val", type=LowerString())
    def cli(val):
        click.echo(f"VAL:{val}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--val", "  HELLO  WORLD  "])
    assert result.exit_code == 0
    assert result.output.strip() == "VAL:hello  world"


def test_param_type_sanitize_invalid_after_sanitize():
    class StrictNumber(click.ParamType):
        name = "strict-number"

        def sanitize(self, value, param, ctx):
            if isinstance(value, str):
                return value.replace("$", "").strip()
            return value

        def convert(self, value, param, ctx):
            try:
                return float(value)
            except ValueError:
                self.fail(f"Invalid number: {value}", param, ctx)

    @click.command()
    @click.option("--price", type=StrictNumber())
    def cli(price):
        click.echo(f"PRICE:{price}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--price", "$  123.45  "])
    assert result.exit_code == 0
    assert "PRICE:123.45" in result.output

    result_err = runner.invoke(cli, ["--price", "$abc"])
    assert result_err.exit_code != 0
    assert "Invalid number" in result_err.output


def test_param_type_default_sanitize_behavior():
    class DefaultType(click.ParamType):
        name = "default"

    t = DefaultType()
    assert t.sanitize("raw", None, None) == "raw"
    assert t("raw") == "raw"


def test_param_type_sanitize_context_and_param_access():
    class ContextTrackingType(click.ParamType):
        name = "tracker"

        def sanitize(self, value, param, ctx):
            if ctx is not None:
                ctx.meta["sanitized_param"] = param.name if param else None
            return value.upper()

        def convert(self, value, param, ctx):
            return value

    @click.command()
    @click.option("--foo", type=ContextTrackingType())
    def cli(foo):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--foo", "bar"])
    assert result.exit_code == 0
