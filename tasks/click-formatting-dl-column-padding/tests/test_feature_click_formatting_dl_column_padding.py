import click
import pytest
from click.testing import CliRunner


def test_write_dl_min_col1_width():
    formatter = click.HelpFormatter(width=80)
    formatter.write_dl(
        [("-a", "Short option")],
        col_max=30,
        col_spacing=2,
        min_col1_width=20,
    )
    output = formatter.getvalue()
    lines = output.splitlines()
    assert len(lines) == 1
    # Term '-a' padded to min width 20 + 2 spacing = 22 leading spaces before description
    assert lines[0].startswith("-a")
    assert "Short option" in lines[0]
    # Check padding spacing between -a and Short option
    # -a is 2 chars, total first_col offset is 22. So 20 spaces after '-a'.
    assert "-a" + " " * 20 + "Short option" in lines[0]


def test_write_dl_custom_col_spacing():
    formatter = click.HelpFormatter(width=80)
    formatter.write_dl(
        [("-f", "File option")],
        col_max=30,
        col_spacing=5,
    )
    output = formatter.getvalue()
    # -f (2) + 5 spacing = 7 offset
    assert "-f" + " " * 5 + "File option" in output


def test_write_dl_zero_negative_spacing():
    formatter = click.HelpFormatter(width=80)
    formatter.write_dl(
        [("-x", "Desc")],
        col_spacing=0,
    )
    output = formatter.getvalue()
    assert "-x" + "Desc" in output


def test_write_dl_min_width_exceeds_max():
    formatter = click.HelpFormatter(width=80)
    formatter.write_dl(
        [("-s", "Desc")],
        col_max=10,
        min_col1_width=25,
        col_spacing=3,
    )
    output = formatter.getvalue()
    # min_col1_width (25) overrides col_max (10), so first_col = 25 + 3 = 28
    assert "-s" + " " * 26 + "Desc" in output


def test_write_dl_empty_description():
    formatter = click.HelpFormatter(width=80)
    formatter.write_dl(
        [("--only-term", "")],
        col_spacing=4,
        min_col1_width=15,
    )
    output = formatter.getvalue()
    assert "--only-term" in output
    assert output.strip() == "--only-term"


def test_click_command_help_with_dl_options():
    @click.command()
    @click.option("--long-flag-name", help="A very descriptive help text.")
    def cli(long_flag_name):
        pass

    # Customize formatting or call get_help
    formatter = click.HelpFormatter(width=80)
    with formatter.section("Options"):
        formatter.write_dl(
            [("--long-flag-name", "A very descriptive help text.")],
            col_spacing=4,
            min_col1_width=25,
        )
    help_text = formatter.getvalue()
    assert "Options:" in help_text
    assert "--long-flag-name" in help_text
    assert "A very descriptive help text." in help_text
