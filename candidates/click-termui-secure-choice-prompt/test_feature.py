import click
import pytest
from click.testing import CliRunner


def test_secure_choice_basic(monkeypatch):
    runner = CliRunner()
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda t: "apple")
    monkeypatch.setattr("click.termui.hidden_prompt_func", lambda t: "apple")

    @click.command()
    def cli():
        res = click.secure_choice("Choose fruit", ["apple", "banana", "cherry"])
        click.echo(f"Selected: {res}")

    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0
    assert "Selected: apple" in result.output


def test_secure_choice_invalid_then_valid(monkeypatch):
    inputs = iter(["orange", "banana"])
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda t: next(inputs))
    monkeypatch.setattr("click.termui.hidden_prompt_func", lambda t: next(inputs))

    @click.command()
    def cli():
        res = click.secure_choice("Choose fruit", ["apple", "banana", "cherry"])
        click.echo(f"Selected: {res}")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert "Error:" in result.output
    assert "Selected: banana" in result.output


def test_secure_choice_empty_choices():
    @click.command()
    def cli():
        click.secure_choice("Choose", [])

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert isinstance(result.exception, ValueError)


def test_secure_choice_default(monkeypatch):
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda t: "")
    monkeypatch.setattr("click.termui.hidden_prompt_func", lambda t: "")

    @click.command()
    def cli():
        res = click.secure_choice("Choose", ["a", "b"], default="b")
        click.echo(f"Selected: {res}")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert "Selected: b" in result.output


def test_secure_choice_abort_eof(monkeypatch):
    def mock_hidden(t):
        raise EOFError()

    monkeypatch.setattr("click.termui.hidden_prompt_func", mock_hidden)

    @click.command()
    def cli():
        click.secure_choice("Choose", ["a", "b"])

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert isinstance(result.exception, click.Abort)


def test_secure_choice_show_choices_flag(monkeypatch):
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda t: "a")
    monkeypatch.setattr("click.termui.hidden_prompt_func", lambda t: "a")

    @click.command()
    def cli():
        click.secure_choice("Password type", ["pin", "token"], show_choices=False)

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert "pin" not in result.output
    assert "token" not in result.output
