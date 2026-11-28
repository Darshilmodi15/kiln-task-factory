Implement support for a custom file permission mode when using `click.open_file` (and its underlying helper/lazy wrappers) with `atomic=True`.

### Detailed Requirements

1. **API Signature & Parameters**:
   - Update `open_file` in `src/click/utils.py` to accept an optional parameter `file_mode: int = 0o666`:
     ```python
     def open_file(
         filename: str | os.PathLike[str],
         mode: str = "r",
         encoding: str | None = None,
         errors: str | None = "strict",
         lazy: bool = False,
         atomic: bool = False,
         file_mode: int = 0o666,
     ) -> t.IO[t.Any]:
     ```
   - Update `_LazyFile.__init__` to accept `file_mode: int = 0o666`:
     ```python
     def __init__(
         self,
         filename: str | os.PathLike[str],
         mode: str = "r",
         encoding: str | None = None,
         errors: str | None = "strict",
         atomic: bool = False,
         file_mode: int = 0o666,
     ) -> None:
     ```

2. **Integration with `open_stream`**:
   - `open_stream` (defined in `click._compat`) accepts `file_mode`. Pass `file_mode=file_mode` into `open_stream(..., atomic=atomic, file_mode=file_mode)`.

3. **Behavior & Edge Cases**:
   - When `atomic=True`, the temporary file created during the atomic write process uses the specified `file_mode`.
   - When `atomic=False`, `file_mode` has no effect (standard open semantics apply).

### Usage Example

```python
import click

# Write a sensitive configuration file atomically with secure permissions (e.g., 0o600)
with click.open_file("secret.conf", "w", atomic=True, file_mode=0o600) as f:
    f.write("api_key=secret123")
```
