import io
import pytest
import click
from click.testing import CliRunner


def test_echo_truncated_basic_truncation():
    """Lines longer than max_width are truncated with default ellipsis."""
    from click import echo_truncated

    buf = io.StringIO()
    echo_truncated("A" * 100, max_width=80, file=buf, nl=False)
    result = buf.getvalue()
    assert len(result) == 80
    assert result.endswith("...")
    assert result == "A" * 77 + "..."


def test_echo_truncated_no_truncation_when_exact_width():
    """A line exactly max_width characters long is not truncated."""
    from click import echo_truncated

    buf = io.StringIO()
    echo_truncated("B" * 10, max_width=10, file=buf, nl=False)
    result = buf.getvalue()
    assert result == "B" * 10
    assert not result.endswith("...")


def test_echo_truncated_no_truncation_when_shorter():
    """A line shorter than max_width is output unchanged."""
    from click import echo_truncated

    buf = io.StringIO()
    echo_truncated("Hello", max_width=20, file=buf, nl=False)
    assert buf.getvalue() == "Hello"


def test_echo_truncated_multiline_independent():
    """Each line in a multi-line message is truncated independently."""
    from click import echo_truncated

    buf = io.StringIO()
    short_line = "short"
    long_line = "x" * 100
    echo_truncated(f"{short_line}\n{long_line}", max_width=10, file=buf, nl=False)
    result = buf.getvalue()
    lines = result.split("\n")
    assert len(lines) == 2
    # Short line is unchanged
    assert lines[0] == "short"
    # Long line is truncated to 10 chars
    assert len(lines[1]) == 10
    assert lines[1].endswith("...")
    assert lines[1] == "x" * 7 + "..."


def test_echo_truncated_none_message():
    """None message is passed through to echo without truncation logic."""
    from click import echo_truncated

    buf = io.StringIO()
    # echo(None) writes an empty string + newline
    echo_truncated(None, max_width=5, file=buf, nl=True)
    result = buf.getvalue()
    # Should behave exactly like echo(None): outputs just a newline
    assert result == "\n"


def test_echo_truncated_ellipsis_equals_max_width():
    """When max_width == len(ellipsis), truncated lines become just the ellipsis."""
    from click import echo_truncated

    buf = io.StringIO()
    echo_truncated("Hello World", max_width=3, ellipsis="...", file=buf, nl=False)
    result = buf.getvalue()
    assert result == "..."


def test_echo_truncated_ellipsis_longer_than_max_width_raises():
    """ValueError is raised when ellipsis is longer than max_width."""
    from click import echo_truncated

    with pytest.raises(ValueError, match="ellipsis length must not exceed max_width"):
        echo_truncated("some text", max_width=2, ellipsis="...")


def test_echo_truncated_custom_ellipsis():
    """Custom ellipsis string is used when truncating."""
    from click import echo_truncated

    buf = io.StringIO()
    echo_truncated("Hello, World!", max_width=10, ellipsis="…", file=buf, nl=False)
    result = buf.getvalue()
    # "…" is 1 character, so we keep 9 chars + "…" = 10 total
    assert len(result) == 10
    assert result.endswith("…")
    assert result == "Hello, Wo…"


def test_echo_truncated_cli_integration():
    """echo_truncated works correctly inside a Click command."""
    from click import echo_truncated

    @click.command()
    @click.argument("text")
    def cmd(text):
        echo_truncated(text, max_width=10, ellipsis="--")

    runner = CliRunner()
    # Short text: no truncation
    result = runner.invoke(cmd, ["Hello"])
    assert result.output.strip() == "Hello"

    # Long text: truncated to 10 chars with "--"
    result = runner.invoke(cmd, ["A" * 20])
    output = result.output.strip()
    assert len(output) == 10
    assert output.endswith("--")
    assert output == "A" * 8 + "--"
