import click
import pytest
from click.testing import CliRunner


def test_open_file_atomic_file_mode(tmp_path):
    fn = tmp_path / "test.txt"
    with click.open_file(fn, "w", atomic=True, file_mode=0o600) as f:
        f.write("hello")
    if not click._compat.WIN:
        import os
        st = os.stat(fn)
        assert (st.st_mode & 0o777) == 0o600


def test_open_file_atomic_default_file_mode(tmp_path):
    fn = tmp_path / "test_default.txt"
    with click.open_file(fn, "w", atomic=True) as f:
        f.write("default")
    if not click._compat.WIN:
        import os
        st = os.stat(fn)
        # Standard umask-adjusted mode or default 0o666 masked by umask
        assert (st.st_mode & 0o600) != 0


def test_open_file_atomic_lazy_file_mode(tmp_path):
    fn = tmp_path / "lazy.txt"
    with click.open_file(fn, "w", lazy=True, atomic=True, file_mode=0o640) as f:
        f.write("lazy")
    if not click._compat.WIN:
        import os
        st = os.stat(fn)
        assert (st.st_mode & 0o777) == 0o640


def test_file_param_type_init_file_mode():
    ft = click.File("w", atomic=True, file_mode=0o600)
    assert ft.file_mode == 0o600


def test_file_param_type_atomic_file_mode(tmp_path):
    fn = tmp_path / "param.txt"
    @click.command()
    @click.option("--out", type=click.File("w", atomic=True, file_mode=0o400))
    def cli(out):
        out.write("param")

    runner = CliRunner()
    result = runner.invoke(cli, ["--out", str(fn)])
    assert result.exit_code == 0
    if not click._compat.WIN:
        import os
        st = os.stat(fn)
        assert (st.st_mode & 0o777) == 0o400
