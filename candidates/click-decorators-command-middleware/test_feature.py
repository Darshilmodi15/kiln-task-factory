import click
import pytest
from click.testing import CliRunner


def test_basic_middleware_execution():
    """Test that middleware executes before and after command."""
    output = []

    def logging_middleware(ctx, cmd, *args, **kwargs):
        output.append("before")
        result = ctx.invoke(cmd, *args, **kwargs)
        output.append("after")
        return result

    @click.command(middleware=[logging_middleware])
    def hello():
        output.append("hello")
        return "result"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 0
    assert output == ["before", "hello", "after"]
    assert result.output == ""


def test_command_with_multiple_middleware():
    """Test that multiple middleware execute in the correct order."""
    output = []

    def first_middleware(ctx, cmd, *args, **kwargs):
        output.append("first_before")
        result = ctx.invoke(cmd, *args, **kwargs)
        output.append("first_after")
        return result

    def second_middleware(ctx, cmd, *args, **kwargs):
        output.append("second_before")
        result = ctx.invoke(cmd, *args, **kwargs)
        output.append("second_after")
        return result

    @click.command(middleware=[first_middleware, second_middleware])
    def hello():
        output.append("hello")
        return "result"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 0
    assert output == ["first_before", "second_before", "hello", "second_after", "first_after"]


def test_middleware_short_circuit():
    """Test that middleware can short-circuit the chain by not calling invoke."""
    output = []

    def short_circuit_middleware(ctx, cmd, *args, **kwargs):
        output.append("short_circuit")
        return "short_circuited_result"

    def normal_middleware(ctx, cmd, *args, **kwargs):
        output.append("normal_before")
        result = ctx.invoke(cmd, *args, **kwargs)
        output.append("normal_after")
        return result

    @click.command(middleware=[normal_middleware, short_circuit_middleware])
    def hello():
        output.append("hello")  # This should never be called
        return "hello_result"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 0
    assert output == ["normal_before", "short_circuit"]
    assert result.output == ""
    assert result.stdout == ""
    assert result.return_value == "short_circuited_result"


def test_middleware_argument_modification():
    """Test that middleware can modify arguments passed to the command."""
    captured_args = []

    def arg_modifier_middleware(ctx, cmd, *args, **kwargs):
        # Modify the arguments
        new_args = tuple(arg + "_modified" for arg in args)
        new_kwargs = {k: v + "_modified" for k, v in kwargs.items()}
        return ctx.invoke(cmd, *new_args, **new_kwargs)

    @click.command(middleware=[arg_modifier_middleware])
    @click.argument('name')
    @click.option('--greeting', default='Hello')
    def greet(name, greeting):
        captured_args.append((name, greeting))
        click.echo(f"{greeting}, {name}!")

    runner = CliRunner()
    result = runner.invoke(greet, ['John', '--greeting', 'Hi'])

    assert result.exit_code == 0
    assert captured_args == [("John_modified", "Hi_modified")]
    assert result.output == "Hi_modified, John_modified!\n"


def test_middleware_exception_propagation():
    """Test that exceptions in middleware propagate correctly."""
    def failing_middleware(ctx, cmd, *args, **kwargs):
        raise ValueError("Middleware error")

    @click.command(middleware=[failing_middleware])
    def hello():
        return "hello"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 1
    assert "Middleware error" in result.output


def test_non_callable_middleware_raises_error():
    """Test that non-callable middleware raises TypeError."""
    with pytest.raises(TypeError, match="All middleware must be callable"):
        @click.command(middleware=[42])
        def hello():
            pass


def test_no_middleware_preserves_original_behavior():
    """Test that commands without middleware work exactly as before."""
    @click.command()
    def hello():
        return "hello"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 0
    assert result.output == ""


def test_empty_middleware_list_preserves_original_behavior():
    """Test that empty middleware list works exactly as before."""
    @click.command(middleware=[])
    def hello():
        return "hello"

    runner = CliRunner()
    result = runner.invoke(hello, [])

    assert result.exit_code == 0
    assert result.output == ""
