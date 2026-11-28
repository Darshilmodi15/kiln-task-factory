Implement a structured JSON error formatting mode on Click exceptions for machine-readable CLI integrations in `src/click/exceptions.py`.

### Requirements

1. Add `to_json(self) -> str` to `ClickException`:
   - Returns a valid, single-line JSON string representing the error.
   - Must be implemented without adding top-level stdlib imports to `src/click/exceptions.py` (import `json` lazily inside `to_json`).
   - Base `ClickException.to_json()` returns a JSON object containing keys:
     - `"error": True` (boolean)
     - `"exit_code": self.exit_code` (integer)
     - `"message": self.format_message()` (string)

2. Override `to_json(self) -> str` in subclass `UsageError`:
   - Inherits base fields (`error`, `exit_code`, `message`).
   - Includes `"command_path": self.ctx.command_path` if `self.ctx` is not None (otherwise `None`).

3. Override `to_json(self) -> str` in subclass `BadParameter`:
   - Extends `UsageError` JSON structure.
   - Determines `param_hint` by checking `self.param_hint` if not None, falling back to `self.param.get_error_hint(self.ctx)` if `self.param` is not None, or `None` otherwise.
   - Computes `hint_val` as `param_hint if isinstance(param_hint, str) else _join_param_hints(param_hint)`.
   - Includes `"param_hint": hint_val`.

4. Override `to_json(self) -> str` in subclass `MissingParameter`:
   - Extends `BadParameter` JSON structure.
   - Determines `param_type` by checking `self.param_type`, falling back to `self.param.param_type_name` if `self.param` is not None.
   - Includes `"param_type": param_type`.

5. Override `to_json(self) -> str` in subclass `NoSuchOption`:
   - Extends `UsageError` JSON structure.
   - Includes `"option_name": self.option_name` and `"possibilities": self.possibilities`.

6. Override `to_json(self) -> str` in subclass `NoSuchCommand`:
   - Extends `UsageError` JSON structure.
   - Includes `"command_name": self.command_name` and `"possibilities": self.possibilities`.

7. Override `to_json(self) -> str` in subclass `FileError`:
   - Extends `ClickException` JSON structure (`error`, `exit_code`, `message`).
   - Includes `"filename": self.filename` and `"ui_filename": self.ui_filename`.
