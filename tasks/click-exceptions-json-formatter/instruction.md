Implement structured JSON error serialization on Click exception classes in `src/click/exceptions.py`.

### Requirements

1. Add a `to_json(self) -> str` method to `ClickException` and its relevant subclasses:
   - The method must return a valid JSON-encoded string (via lazy import of the `json` module).
   - Do not add top-level standard library imports to `src/click/exceptions.py`.

2. **`ClickException.to_json()`**:
   - Returns a JSON object with keys:
     - `"error"`: boolean `True`
     - `"exit_code"`: integer `self.exit_code`
     - `"message"`: string from `self.format_message()`

3. **`UsageError.to_json()`**:
   - Extends the base `ClickException` structure by including:
     - `"command_path"`: string representation of `self.ctx.command_path` if `self.ctx` is not `None`, otherwise `None`.

4. **`BadParameter.to_json()`**:
   - Extends the `UsageError` structure by including:
     - `"param_hint"`: string or sequence of strings identifying the parameter, resolving `self.param_hint` if available, falling back to the parameter's error hint when `self.param` is present, or `None` otherwise. Format sequence hints appropriately using the internal joining helper.

5. **`MissingParameter.to_json()`**:
   - Extends the `BadParameter` structure by including:
     - `"param_type"`: string or `None` representing the expected parameter type (checking `self.param_type` or falling back to `self.param.param_type_name`).

6. **`NoSuchOption.to_json()`**:
   - Extends the `UsageError` structure by including:
     - `"option_name"`: string identifier of the unrecognized option (`self.option_name`).
     - `"possibilities"`: sequence of suggested option strings (`self.possibilities`).

7. **`NoSuchCommand.to_json()`**:
   - Extends the `UsageError` structure by including:
     - `"command_name"`: string identifier of the unrecognized command (`self.command_name`).
     - `"possibilities"`: sequence of suggested command strings (`self.possibilities`).

8. **`FileError.to_json()`**:
   - Extends the base `ClickException` structure (without `command_path`) by including:
     - `"filename"`: raw filename string (`self.filename`).
     - `"ui_filename"`: user-interface formatted filename string (`self.ui_filename`).
