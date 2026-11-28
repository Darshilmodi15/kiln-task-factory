import pytest


def _fn():
    from click.utils import format_count

    return format_count


@pytest.mark.parametrize(
    ("count", "expected"),
    [(1, "1 file"), (3, "3 files"), (0, "0 files"), (-1, "-1 files")],
)
def test_default_plural(count, expected):
    assert _fn()(count, "file") == expected


def test_custom_plural():
    fn = _fn()
    assert fn(2, "child", "children") == "2 children"
    assert fn(1, "child", "children") == "1 child"
