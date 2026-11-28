The `click.prompt()` function in `src/click/termui.py` is extended to support an optional `validator` callback parameter (`validator: t.Optional[t.Callable[[str], bool]] = None`) specifically designed for validating prompt inputs (such as secure/hidden passwords) with custom requirements.

### Specification:
- Add `validator: t.Callable[[str], bool] | None = None` to `click.prompt()` parameter list and its `@t.overload` signatures.
- When `validator` is provided, validation should happen **before** confirmation prompt checks or **after** confirmation prompt checks as appropriate (or run validation on the primary value; specifically, when both `confirmation_prompt` and `validator` are used, validating the value before confirmation prevents prompting the user to confirm a weak/invalid password).
- If `validator(value)` returns `False` (or raises any exception during validation), `click.prompt()` must print `Error: Invalid input.` using `echo` with `err=err`, and re-prompt the user from the beginning.
- Ensure all existing tests pass and backwards compatibility is fully preserved.

### Files to edit:
- `src/click/termui.py`
