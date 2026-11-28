Implement the `isolated_env` context manager on `CliRunner` in `src/click/testing.py` to allow temporarily setting and unsetting environment variables during tests.

### Specifications

1. **Method Signature & Location**:
   - Add `isolated_env` to class `CliRunner` in `src/click/testing.py`.
   - Signature:
     ```python
     @contextlib.contextmanager
     def isolated_env(self, env: t.Mapping[str, t.Optional[str]]) -> t.Iterator[None]:
         ...
     ```

2. **Behavior**:
   - Temporarily updates `os.environ` with the key-value pairs provided in the `env` mapping.
   - If a key in `env` maps to `None`, the environment variable is explicitly deleted from `os.environ` if present (ignoring any `KeyError` if it was already absent).
   - Properly restores all modified, added, or deleted environment variables to their original states upon exiting the context, even if an exception occurs inside the context.
   - Supports nesting (multiple `isolated_env` or combined with runner invocation) correctly, restoring the prior state upon exit.

3. **Usage Example**:
   ```python
   runner = CliRunner()
   with runner.isolated_env({"MY_VAR": "new_val", "OLD_VAR": None}):
       assert os.environ.get("MY_VAR") == "new_val"
       assert "OLD_VAR" not in os.environ
   ```
