import os
import click
import pytest
from click.testing import CliRunner


def test_isolated_env_basic():
    runner = CliRunner()
    assert "CLICK_TEST_VAR" not in os.environ
    with runner.isolated_env({"CLICK_TEST_VAR": "hello"}):
        assert os.environ.get("CLICK_TEST_VAR") == "hello"
    assert "CLICK_TEST_VAR" not in os.environ


def test_isolated_env_unset():
    os.environ["CLICK_TEST_UNSET"] = "exists"
    runner = CliRunner()
    try:
        with runner.isolated_env({"CLICK_TEST_UNSET": None}):
            assert "CLICK_TEST_UNSET" not in os.environ
        assert os.environ.get("CLICK_TEST_UNSET") == "exists"
    finally:
        os.environ.pop("CLICK_TEST_UNSET", None)


def test_isolated_env_exception_restoration():
    runner = CliRunner()
    os.environ["CLICK_TEST_EXC"] = "original"
    try:
        with pytest.raises(RuntimeError):
            with runner.isolated_env({"CLICK_TEST_EXC": "changed", "CLICK_TEST_NEW": "val"}):
                assert os.environ.get("CLICK_TEST_EXC") == "changed"
                raise RuntimeError("fail")
        assert os.environ.get("CLICK_TEST_EXC") == "original"
        assert "CLICK_TEST_NEW" not in os.environ
    finally:
        os.environ.pop("CLICK_TEST_EXC", None)


def test_isolated_env_nested():
    runner = CliRunner()
    os.environ["CLICK_TEST_NESTED"] = "level0"
    try:
        with runner.isolated_env({"CLICK_TEST_NESTED": "level1"}):
            assert os.environ.get("CLICK_TEST_NESTED") == "level1"
            with runner.isolated_env({"CLICK_TEST_NESTED": "level2"}):
                assert os.environ.get("CLICK_TEST_NESTED") == "level2"
            assert os.environ.get("CLICK_TEST_NESTED") == "level1"
        assert os.environ.get("CLICK_TEST_NESTED") == "level0"
    finally:
        os.environ.pop("CLICK_TEST_NESTED", None)


def test_isolated_env_with_click_command():
    @click.command()
    def cli():
        click.echo(os.environ.get("CLICK_CLI_VAR", "default"))

    runner = CliRunner()
    with runner.isolated_env({"CLICK_CLI_VAR": "isolated"}):
        result = runner.invoke(cli)
    assert result.output.strip() == "isolated"
    assert "CLICK_CLI_VAR" not in os.environ


def test_isolated_env_multiple_vars():
    runner = CliRunner()
    os.environ["VAR_TO_DELETE"] = "bye"
    try:
        with runner.isolated_env({
            "VAR_TO_ADD": "added",
            "VAR_TO_DELETE": None,
        }):
            assert os.environ.get("VAR_TO_ADD") == "added"
            assert "VAR_TO_DELETE" not in os.environ
        assert os.environ.get("VAR_TO_ADD") is None
        assert os.environ.get("VAR_TO_DELETE") == "bye"
    finally:
        os.environ.pop("VAR_TO_DELETE", None)
        os.environ.pop("VAR_TO_ADD", None)
