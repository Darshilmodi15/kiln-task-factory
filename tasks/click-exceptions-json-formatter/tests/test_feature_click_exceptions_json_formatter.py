import click
import pytest
import json

def test_click_exception_to_json():
    exc = click.ClickException("custom error")
    data = json.loads(exc.to_json())
    assert data["error"] is True
    assert data["exit_code"] == 1
    assert data["message"] == "custom error"

def test_usage_error_to_json():
    exc = click.UsageError("usage failed")
    data = json.loads(exc.to_json())
    assert data["error"] is True
    assert data["exit_code"] == 2
    assert "usage failed" in data["message"]
    assert data["command_path"] is None

def test_bad_parameter_to_json():
    exc = click.BadParameter("invalid input", param_hint="my-param")
    res = json.loads(exc.to_json())
    assert res["error"] is True
    assert res["exit_code"] == 2
    assert "invalid input" in res["message"]
    assert res["param_hint"] == "my-param"

def test_missing_parameter_to_json():
    exc = click.MissingParameter(message="is required", param_type="option", param_hint="foo")
    res = json.loads(exc.to_json())
    assert res["error"] is True
    assert res["exit_code"] == 2
    assert res["param_type"] == "option"
    assert res["param_hint"] == "foo"

def test_no_such_option_to_json():
    exc = click.NoSuchOption("--foo", possibilities=["--food", "--fool"])
    res = json.loads(exc.to_json())
    assert res["error"] is True
    assert res["option_name"] == "--foo"
    assert "--food" in res["possibilities"]

def test_no_such_command_to_json():
    exc = click.NoSuchCommand("bar", possibilities=["baz", "qux"])
    res = json.loads(exc.to_json())
    assert res["error"] is True
    assert res["command_name"] == "bar"
    assert "baz" in res["possibilities"]

def test_file_error_to_json():
    exc = click.FileError("test.txt", hint="permission denied")
    res = json.loads(exc.to_json())
    assert res["error"] is True
    assert res["filename"] == "test.txt"
    assert "permission denied" in res["message"]
