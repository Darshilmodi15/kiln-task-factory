import click
import pytest
from click.testing import CliRunner


def test_multiculumn_dl_basic():
    formatter = click.formatting.HelpFormatter(width=80)
    formatter.write_multiculumn_dl(
        [
            ("alpha", "Value A"),
            ("beta", "Value B"),
        ],
        col_spacing=4,
    )
    output = formatter.getvalue()
    assert "alpha" in output
    assert "Value A" in output
    assert "beta" in output
    assert "Value B" in output


def test_multiculumn_dl_empty_rows():
    formatter = click.formatting.HelpFormatter(width=80)
    formatter.write_multiculumn_dl([], col_spacing=4)
    assert formatter.getvalue() == ""


def test_multiculumn_dl_empty_terms_and_definitions():
    formatter = click.formatting.HelpFormatter(width=80)
    formatter.write_multiculumn_dl(
        [
            ("", "Only definition"),
            ("Only term", ""),
            ("", ""),
        ],
        col_spacing=2,
    )
    output = formatter.getvalue()
    assert "Only definition" in output
    assert "Only term" in output


def test_multiculumn_dl_narrow_width():
    formatter = click.formatting.HelpFormatter(width=30)
    formatter.write_multiculumn_dl(
        [
            ("verylongtermone", "longdefinitionone"),
            ("verylongtermtwo", "longdefinitiontwo"),
        ],
        col_spacing=2,
    )
    output = formatter.getvalue()
    assert "verylong" in output
    assert "longdefi" in output


def test_multiculumn_dl_single_row():
    formatter = click.formatting.HelpFormatter(width=80)
    formatter.write_multiculumn_dl(
        [
            ("lonely", "row"),
        ],
        col_spacing=4,
    )
    output = formatter.getvalue()
    assert "lonely" in output
    assert "row" in output


def test_multiculumn_dl_indentation():
    formatter = click.formatting.HelpFormatter(width=80)
    formatter.indent()
    formatter.write_multiculumn_dl(
        [
            ("item1", "desc1"),
            ("item2", "desc2"),
        ],
        col_spacing=4,
    )
    output = formatter.getvalue()
    assert output.startswith("    item1")


def test_multiculumn_dl_three_columns():
    formatter = click.formatting.HelpFormatter(width=100)
    formatter.write_multiculumn_dl(
        [
            ("col1a", "col2a", "col3a"),
            ("col1b", "col2b", "col3b"),
        ],
        col_spacing=3,
    )
    output = formatter.getvalue()
    assert "col1a" in output
    assert "col2a" in output
    assert "col3a" in output
    assert "col3b" in output
