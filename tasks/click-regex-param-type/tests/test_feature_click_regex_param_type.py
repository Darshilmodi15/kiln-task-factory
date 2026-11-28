import click
import pytest
from click.testing import CliRunner


def test_regexp_string_pattern():
    from click.types import Regexp

    @click.command()
    @click.option("--code", type=Regexp(r"^[A-Z]{3}-\d{4}$"))
    def cli(code):
        click.echo(f"code: {code}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--code", "ABC-1234"])
    assert result.exit_code == 0
    assert result.output.strip() == "code: ABC-1234"

    result = runner.invoke(cli, ["--code", "abc-1234"])
    assert result.exit_code != 0
    assert "is not a valid value" in result.output


def test_regexp_compiled_pattern():
    import re
    from click.types import Regexp

    pattern = re.compile(r"^\d{2}/\d{2}$")

    @click.command()
    @click.option("--date", type=Regexp(pattern))
    def cli(date):
        click.echo(f"date: {date}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--date", "12/34"])
    assert result.exit_code == 0
    assert result.output.strip() == "date: 12/34"

    result = runner.invoke(cli, ["--date", "12-34"])
    assert result.exit_code != 0


def test_regexp_custom_message():
    from click.types import Regexp

    @click.command()
    @click.option("--username", type=Regexp(r"^[a-z]+$", message="Value {value!r} must be lowercase letters."))
    def cli(username):
        click.echo(username)

    runner = CliRunner()
    result = runner.invoke(cli, ["--username", "Admin"])
    assert result.exit_code != 0
    assert "Value 'Admin' must be lowercase letters." in result.output


def test_regexp_to_info_dict():
    from click.types import Regexp

    param_type = Regexp(r"^test.*$")
    info = param_type.to_info_dict()
    assert info["param_type"] == "Regexp"
    assert info["name"] == "regexp"
    assert info["match"] == "^test.*$"


def test_regexp_repr():
    from click.types import Regexp

    param_type = Regexp(r"abc")
    assert repr(param_type) == "<Regexp 'abc'>"


def test_regexp_integration_with_argument():
    from click.types import Regexp

    @click.command()
    @click.argument("slug", type=Regexp(r"^[a-z0-9-]+$"))
    def cli(slug):
        click.echo(slug)

    runner = CliRunner()
    result = runner.invoke(cli, ["my-valid-slug"])
    assert result.exit_code == 0
    assert result.output.strip() == "my-valid-slug"

    result = runner.invoke(cli, ["Invalid_Slug"])
    assert result.exit_code != 0
