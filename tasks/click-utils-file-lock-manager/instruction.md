Add a `FileLock` class to `src/click/utils.py` providing a file‑based locking mechanism for CLI tools that need to coordinate access to shared resources across processes. The lock is implemented using a regular file (the lockfile) created with `os.open` and `O_EXCL` to guarantee atomicity on POSIX and Windows. The class must be a context manager and support explicit `acquire`/`release` methods.

**Public API** (exact signatures):

```python
class FileLock:
    def __init__(self, lockfile_path: str | os.PathLike[str], timeout: float = 30.0, poll_interval: float = 0.1):
        """
        :param lockfile_path: Path to the lock file. Must be a string or PathLike.
        :param timeout: Maximum seconds to wait for the lock. If timeout is 0, acquire blocks forever.
                        If timeout is negative, acquire fails immediately if the lock is held.
        :param poll_interval: Seconds between retries when waiting for the lock (ignored if timeout <= 0).
        """
    def __enter__(self) -> FileLock:
        """Acquire the lock and return self."""
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Release the lock."""
    def acquire(self) -> None:
        """Acquire the lock, waiting up to `timeout` seconds.
           Raises `click.exceptions.ClickException` with a descriptive message on failure.
        """
    def release(self) -> None:
        """Release the lock. Idempotent; calling release on an already‑released lock does nothing.
           Raises `click.exceptions.ClickException` if the lock is not held by this instance.
        """
    @property
    def is_locked(self) -> bool:
        """Return True if this instance currently holds the lock."""
```

**Behavior**:

- The lock file is created with `os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)`. This ensures atomic creation; if the file already exists, `OSError` with `errno.EEXIST` is raised.
- On Windows, `os.O_EXCL` works correctly for `os.open` (the lock is cross‑process).
- The lock file is written with the current process PID (`os.getpid()`) as a string, followed by a newline, to help debugging stale locks.
- If `timeout` is 0, `acquire` waits forever (polling every `poll_interval` seconds).
- If `timeout` is negative, `acquire` attempts exactly once and raises on failure.
- If `timeout` > 0, `acquire` retries every `poll_interval` seconds until the lock is acquired or timeout expires.
- Stale lock detection: if the lock file exists but the PID inside is not alive (on POSIX systems only, using `os.kill(pid, 0)`), the lock is considered stale and is removed (by deleting the file) before retrying. On Windows, stale detection is not performed because there is no safe way to check if a PID is alive across processes; stale locks must be cleaned manually or via timeout.
- Permission errors (e.g., `errno.EACCES`) when creating the lock file raise a `ClickException` with a message like `"Could not create lock file {lockfile_path}: permission denied."`.
- Timeout expiration raises `ClickException` with `"Timeout waiting for lock file {lockfile_path} after {timeout} seconds."`.
- If `release` is called when the lock is not held (e.g., after a failed acquire, or after already released), it raises `ClickException` with `"Lock file {lockfile_path} is not held by this instance."`.
- The lock file is removed on `release` (using `os.unlink`). If the file is already gone, `release` still succeeds (idempotent).
- The `is_locked` property returns `True` only after a successful `acquire` and before the corresponding `release`.
- The class must be importable as `from click.utils import FileLock`.

**Edge cases**:

- Lock file already exists but is stale (PID dead) → remove and retry.
- Permission denied → raise `ClickException`.
- Timeout exceeded → raise `ClickException`.
- Negative timeout → immediate failure.
- Nested acquires on the same instance are not allowed (raise `ClickException`).
- The lock file is created with mode `0o644` (readable by others).
- All `OSError` exceptions are caught and wrapped into `ClickException` with a descriptive message.

**Examples**:

```python
from click.utils import FileLock

# Simple context manager
with FileLock("/tmp/myapp.lock"):
    do_critical_work()

# Explicit acquire/release
lock = FileLock("/tmp/myapp.lock", timeout=5)
lock.acquire()
try:
    do_work()
finally:
    lock.release()

# Check lock status
lock = FileLock("/tmp/myapp.lock")
print(lock.is_locked)  # False
lock.acquire()
print(lock.is_locked)  # True
lock.release()
print(lock.is_locked)  # False
```

**Implementation notes**:

- Do NOT add any new top‑level imports to `src/click/utils.py`. Import `os`, `time`, `errno` inside the class methods as needed.
- Raise `click.exceptions.ClickException` (import it inside the method).
- Ensure the lock works on both POSIX and Windows (rely on `os.O_EXCL`).
- The PID written to the lock file is for debugging only; stale detection uses it on POSIX.
- The lock file is created in the directory of `lockfile_path`; ensure the directory exists (let `OSError` propagate if it doesn't).
- The class must be placed near the end of `src/click/utils.py`, after existing utilities and before the `__getattr__` function.
