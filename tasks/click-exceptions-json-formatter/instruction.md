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
   - Includes `"param_hint": param_hint` where `param_hint` is the raw string/sequence or resolved hint without extra quote wrapping from `_join_param_hints` if passed as a string or matching how `format_message` uses it (specifically, returning the unquoted string if `param_hint` was passed directly as a string, or `_join_param_hints` representation). Let's be precise: `param_hint` in `BadParameter.to_json()` should be `self.param_hint` if it's a string, or `self.param.name` / `self.param.get_error_hint(self.ctx)` / `_join_param_hints(...)`. To align with standard expectations where `param_hint="my-param"` yields `"my-param"`, `param_hint` value should be `self.param_hint if isinstance(self.param_hint, str) else _join_param_hints(param_hint)` or similar. Let's make sure `param_hint` in JSON correctly returns the unquoted string when given as a plain string, e.g., `"my-param"`.

4. Override `to_json(self) -> str` in subclass `MissingParameter`:
   - Extends `BadParameter` JSON structure.
   - Includes `"param_type": param_type`.

5. Override `to_json(self) -> str` in subclass `NoSuchOption`:
   - Includes `"option_name": self.option_name` and `"possibilities": self.possibilities`.

6. Override `to_json(self) -> str` in subclass `NoSuchCommand`:
   - Includes `"command_name": self.command_name` and `"possibilities": self.possibilities`.

7. Override `to_json(self) -> str` in subclass `FileError`:
   - Includes `"filename": self.filename` and `"ui_filename": self.ui_filename`.
