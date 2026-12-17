import click
import pytest
from click.testing import CliRunner


def test_timeout_success():
    from click.decorators import timeout

    @click.command()
    @timeout(2.0)
    def cli():
        click.echo("fast-done")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert "fast-done" in result.output


def test_timeout_exceeded():
    import time
    from click.decorators import timeout

    @click.command()
    @timeout(0.1, error_message="Custom timeout reached.")
    def cli():
        time.sleep(0.5)

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert "Custom timeout reached." in result.output


def test_timeout_default_error_message():
    import time
    from click.decorators import timeout

    @click.command()
    @timeout(0.05)
    def cli():
        time.sleep(0.4)

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code != 0
    assert "Command execution timed out." in result.output


def test_timeout_command_object_wrapping():
    import time
    from click.decorators import timeout

    def slow_func():
        time.sleep(0.4)

    cmd = click.Command("slow", callback=slow_func)
    guarded_cmd = timeout(0.05, error_message="Object timeout")(cmd)

    runner = CliRunner()
    result = runner.invoke(guarded_cmd)
    assert result.exit_code != 0
    assert "Object timeout" in result.output


def test_timeout_on_raw_function():
    import time
    from click.decorators import timeout

    @timeout(0.05, error_message="Func timeout")
    def sleepy():
        time.sleep(0.4)

    with pytest.raises(click.ClickException) as exc_info:
        sleepy()
    assert "Func timeout" in str(exc_info.value)


def test_timeout_module_export():
    assert hasattr(click, "timeout")
    assert callable(click.timeout)
