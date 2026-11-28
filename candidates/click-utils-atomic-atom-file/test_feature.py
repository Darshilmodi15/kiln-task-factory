import click
import pytest
from click.testing import CliRunner

def test_atomic_file_success(tmp_path):
    from click.utils import atomic_file
    target = tmp_path / "test.txt"
    with atomic_file(target, "w", encoding="utf-8") as f:
        f.write("hello atomic")

    assert target.read_text(encoding="utf-8") == "hello atomic"

def test_atomic_file_binary(tmp_path):
    from click.utils import atomic_file
    target = tmp_path / "test.bin"
    with atomic_file(target, "wb") as f:
        f.write(b"binary data")

    assert target.read_bytes() == b"binary data"

def test_atomic_file_exception_cleanup(tmp_path):
    from click.utils import atomic_file
    target = tmp_path / "test.txt"
    target.write_text("initial content", encoding="utf-8")

    with pytest.raises(ValueError, match="fail"):
        with atomic_file(target, "w", encoding="utf-8") as f:
            f.write("new content")
            raise ValueError("fail")

    assert target.read_text(encoding="utf-8") == "initial content"
    leftovers = list(tmp_path.glob(".click_atomic_*"))
    assert len(leftovers) == 0

def test_atomic_file_creates_directory(tmp_path):
    from click.utils import atomic_file
    target = tmp_path / "sub" / "dir" / "test.txt"
    with atomic_file(target, "w", encoding="utf-8") as f:
        f.write("nested content")

    assert target.read_text(encoding="utf-8") == "nested content"

def test_atomic_file_error_mode(tmp_path):
    from click.utils import atomic_file
    target = tmp_path / "errors.txt"
    with atomic_file(target, "w", encoding="utf-8", errors="replace") as f:
        f.write("test errors")

    assert target.read_text(encoding="utf-8") == "test errors"
