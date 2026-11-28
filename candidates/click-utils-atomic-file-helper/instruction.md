Create an atomic file writing helper context manager in `click.utils` named `atomic_open_file`.

### Requirements & Behavior
1. **Signature & Location**:
   - Add `atomic_open_file` to `src/click/utils.py`.
   - Decorate with `@contextlib.contextmanager`.
   - Signature:
     ```python
     @contextlib.contextmanager
     def atomic_open_file(
         filename: t.Union[str, os.PathLike[str]],
         mode: str = "w",
         encoding: t.Optional[str] = None,
     ) -> t.Iterator[t.IO[t.Any]]:
         ...
     ```
2. **Atomic Writing Mechanism**:
   - It should write data to a temporary file created in the same directory as the target `filename` (ensuring cross-filesystem compatibility).
   - Upon successful completion of the `with` block, the temporary file is closed and renamed (replaced) to the target `filename`.
   - If an exception occurs inside the `with` block, the temporary file is closed and cleaned up (removed), and the target file is left untouched.
3. **File Permissions**:
   - If the target file already exists prior to opening, preserve its file permissions (stat mode/permissions) on the newly written file before replacement. If the target file does not exist, standard temporary file creation permissions apply.
4. **Imports**:
   - Obey the strict click rule: **NEVER add new top-level stdlib imports** (like `import tempfile` or `import contextlib`) to `src/click/utils.py`. Import required stdlib modules lazily *inside* `atomic_open_file`.

### Example Usage
```python
import click

with click.utils.atomic_open_file("config.json", "w") as f:
    f.write('{"key": "value"}')
```
