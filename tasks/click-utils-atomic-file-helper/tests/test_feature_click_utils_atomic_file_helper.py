import click
import pytest
from click.testing import CliRunner

def test_atomic_open_file_success(tmp_path):
    from click.utils import atomic_open_file

    target = tmp_path / "test.txt"
    with atomic_open_file(target, "w") as f:
        f.write("hello atomic")

    assert target.exists()
    assert target.read_text() == "hello atomic"

def test_atomic_open_file_exception_cleanup(tmp_path):
    from click.utils import atomic_open_file

    target = tmp_path / "test.txt"
    target.write_text("initial content")

    with pytest.raises(ValueError, match="fail"):
        with atomic_open_file(target, "w") as f:
            f.write("new content")
            raise ValueError("fail")

    # Target should remain untouched and no temp files left behind
    assert target.read_text() == "initial content"
    assert len(list(tmp_path.iterdir())) == 1

def test_atomic_open_file_preserves_permissions(tmp_path):
    import os
    from click.utils import atomic_open_file

    target = tmp_path / "secure.txt"
    target.write_text("secret")
    os.chmod(target, 0o600)

    with atomic_open_file(target, "w") as f:
        f.write("updated secret")

    assert target.read_text() == "updated secret"
    # Check that permissions were preserved (on systems supporting posix mode bits)
    if hasattr(os, "stat"):
        mode = os.stat(target).st_mode & 0o777
        assert mode == 0o600

def test_atomic_open_file_creates_missing_dirs(tmp_path):
    from click.utils import atomic_open_file

    target = tmp_path / "sub" / "dir" / "file.txt"
    with atomic_open_file(target, "w") as f:
        f.write("nested")

    assert target.exists()
    assert target.read_text() == "nested"

def test_open_file_with_atomic_flag(tmp_path):
    target = tmp_path / "atomic_param.txt"
    with click.open_file(target, "w", atomic=True) as f:
        f.write("via open_file")

    assert target.exists()
    assert target.read_text() == "via open_file"
