Implement `max_attempts` support on `click.prompt` in `src/click/termui.py`.

### Specifications

1. **API Signature Update**:
   Update `click.prompt` to accept an optional keyword parameter `max_attempts: t.Optional[int] = None`.
   Update both `@t.overload` definitions and the function definition accordingly:
   ```python
   max_attempts: int | None = None
   ```

2. **Behavior**:
   - When `max_attempts` is provided and is an integer:
     - If `max_attempts <= 0`, raise `BadParameter` immediately before prompting.
     - Track the number of failed validation attempts (including `UsageError` from `value_proc` / type conversion and confirmation mismatch).
     - Each time validation fails, increment the attempt counter.
     - Once `max_attempts` is reached (i.e. number of failures equals `max_attempts`), raise a `BadParameter` exception. When `BadParameter` is raised by click command invocation or caught internally, ensure the message conforms to Click's expected error reporting (or raise `BadParameter(_("Maximum attempts exceeded."))` which Click formats nicely as `Error: Invalid value: Maximum attempts exceeded.` or similar).
     - Successful input resets or bypasses attempt limits and returns the validated result.
   - Backwards compatibility: If `max_attempts` is `None`, prompt indefinitely as before.
