import click
import pytest
from click.testing import CliRunner


def test_write_dl_right_alignment():
    from click.formatting import HelpFormatter

    formatter = HelpFormatter(width=60)
    formatter.write_dl(
        [
            ("foo", "Short foo description."),
            ("verylongtermname", "Long term description."),
        ],
        col_max=16,
        col_spacing=2,
        align="right",
    )
    output = formatter.getvalue()
    lines = output.splitlines()
    assert lines[0] == "           foo  Short foo description."
    assert "verylongtermname" in lines[1]


def test_write_dl_center_alignment():
    from click.formatting import HelpFormatter

    formatter = HelpFormatter(width=60)
    formatter.write_dl(
        [
            ("bar", "Bar description."),
        ],
        col_max=10,
        col_spacing=2,
        align="center",
    )
    output = formatter.getvalue()
    lines = output.splitlines()
    assert lines[0] == "   bar    Bar description."


def test_write_dl_invalid_alignment():
    from click.formatting import HelpFormatter

    formatter = HelpFormatter()
    with pytest.raises(ValueError, match="Invalid alignment"):
        formatter.write_dl([("foo", "bar")], align="diagonal")


def test_write_dl_empty_second_column():
    from click.formatting import HelpFormatter

    formatter = HelpFormatter(width=60)
    formatter.write_dl(
        [
            ("foo", ""),
            ("bar", "Description for bar."),
        ],
        col_max=10,
        align="right",
    )
    output = formatter.getvalue()
    lines = output.splitlines()
    assert lines[0] == "       foo"
    assert "bar" in lines[1]


def test_write_dl_click_command_integration():
    @click.command()
    @click.option("--verbose", "-v", is_flag=True, help="Enable verbose output.")
    def cli(verbose):
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "--verbose, -v" in result.output
    assert "Enable verbose output." in result.output
