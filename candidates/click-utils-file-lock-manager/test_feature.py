import os
import tempfile
import time
import subprocess
import sys
import pytest
import click


def test_filelock_basic():
    """Test basic acquire/release and context manager."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        lock = FileLock(tmp.name, timeout=-1)  # negative timeout: immediate fail if locked
        assert not lock.is_locked
        lock.acquire()
        assert lock.is_locked
        lock.release()
        assert not lock.is_locked

        # Context manager
        with FileLock(tmp.name) as l2:
            assert l2.is_locked
        assert not l2.is_locked


def test_filelock_timeout():
    """Test timeout behavior."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        # Hold lock in this process
        lock1 = FileLock(tmp.name, timeout=-1)
        lock1.acquire()

        # Another instance with short timeout should fail
        lock2 = FileLock(tmp.name, timeout=0.1)
        start = time.monotonic()
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock2.acquire()
        elapsed = time.monotonic() - start
        assert "timeout" in str(exc.value).lower()
        assert elapsed >= 0.09  # Should have waited roughly the timeout

        lock1.release()
        # Now it should acquire instantly
        lock2.acquire()
        lock2.release()


def test_filelock_negative_timeout():
    """Test immediate failure with negative timeout."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        lock1 = FileLock(tmp.name, timeout=-1)
        lock1.acquire()

        lock2 = FileLock(tmp.name, timeout=-1)
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock2.acquire()
        assert "already held" in str(exc.value).lower()

        lock1.release()
        # After release, acquire with negative timeout should succeed
        lock2.acquire()
        lock2.release()


def test_filelock_stale_lock_posix():
    """Test stale lock detection on POSIX."""
    if os.name != "posix":
        pytest.skip("Stale detection only on POSIX")
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        # Write a lock file with a non‑existent PID
        with open(tmp.name, "w") as f:
            f.write("999999\n")
        # Should be detected as stale and removed, lock acquired
        lock = FileLock(tmp.name, timeout=-1)
        lock.acquire()  # Should succeed because stale lock is removed
        assert lock.is_locked
        lock.release()


def test_filelock_permission_error():
    """Test permission denied when creating lock file."""
    from click.utils import FileLock

    if os.name == "nt":
        pytest.skip("Permission test tricky on Windows")
    # Create a directory that is read‑only.
    dirpath = tempfile.mkdtemp()
    lockfile = os.path.join(dirpath, "test.lock")
    os.chmod(dirpath, 0o444)  # read‑only directory
    try:
        lock = FileLock(lockfile)
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock.acquire()
        assert "permission denied" in str(exc.value).lower()
    finally:
        os.chmod(dirpath, 0o755)
        os.rmdir(dirpath)


def test_filelock_nested_acquire():
    """Test that acquiring an already‑held lock on same instance raises."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        lock = FileLock(tmp.name)
        lock.acquire()
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock.acquire()
        assert "already held" in str(exc.value).lower()
        lock.release()


def test_filelock_release_unheld():
    """Test releasing a lock that is not held raises."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        lock = FileLock(tmp.name)
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock.release()
        assert "not held" in str(exc.value).lower()


def test_filelock_cross_process():
    """Test lock works across separate processes."""
    from click.utils import FileLock

    with tempfile.NamedTemporaryFile() as tmp:
        lockfile = tmp.name
        # Hold lock in subprocess
        code = f"""
import sys
sys.path.insert(0, r'{os.path.dirname(os.path.dirname(__file__))}')
from click.utils import FileLock
lock = FileLock(r'{lockfile}', timeout=5)
lock.acquire()
import time
time.sleep(0.5)  # hold lock a bit
lock.release()
"""
        proc = subprocess.Popen([sys.executable, "-c", code])
        # In parent, try to acquire with a short timeout
        lock = FileLock(lockfile, timeout=0.3)
        # Should fail because subprocess holds it
        with pytest.raises(click.exceptions.ClickException) as exc:
            lock.acquire()
        assert "timeout" in str(exc.value).lower()
        proc.wait()
        # Now lock should be free
        lock.acquire()
        lock.release()
