Add the `atomic_file` utility context manager to `src/click/utils.py`.

### Requirements

1. **Class Signature & Base**:
   ```python
   class atomic_file(contextlib.AbstractContextManager[t.IO[t.Any]]):
       def __init__(
           self,
           filename: str | os.PathLike[str],
           mode: str = "w",
           encoding: str | None = None,
           errors: str | None = None,
       ) -> None:
           ...
   ```

2. **Behavior**:
   - Opens a temporary file in the same directory as the target `filename`.
   - Upon entering the context (`__enter__`), returns the open file object.
   - If an exception occurs inside the context block (`__exit__`), the temporary file is closed and removed, leaving the target file untouched.
   - If the block completes successfully, the temporary file is closed and atomically replaced over the target file (using `os.replace`).
   - Supports modes such as `'w'`, `'wb'`, etc., consistent with standard file opening.
   - **CRITICAL**: Do NOT add any new top-level stdlib imports to `src/click/utils.py` (to respect `tests/test_imports.py::test_light_imports`). Import any required modules like `contextlib` or `tempfile` lazily inside methods or functions, OR use fully qualified references / lazy import if needed. Since `atomic_file` is defined at module level and inherits from `contextlib.AbstractContextManager`, import `contextlib` lazily or inside the class body / methods, or import it locally.

3. **Usage Example**:
   ```python
   with atomic_file("output.txt", "w", encoding="utf-8") as f:
       f.write("hello world")
   ```
