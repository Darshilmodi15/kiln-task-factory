# Task: Add Timeout Support to Confirmation Prompts

Implement timeout support for `click.confirm()` in `src/click/termui.py`.

## API Signature and Behavior
Update `click.confirm` signature and behavior:
```python
def confirm(
    text: str,
    default: bool | None = False,
    abort: bool = False,
    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
    timeout: float | int | None = None,
) -> bool:
```

- If `timeout` is provided (as a positive number of seconds, `float` or `int`), wait for user input up to `timeout` seconds.
- If the user does not provide input before the timeout expires, automatically return the configured `default` value (or raise `Abort` if `abort=True` and the default resolves to negative/`False`, matching normal negative answer behavior).
- When `CliRunner` or non-interactive/non-TTY streams are used (or when `select()` is not supported/raises exceptions like in mocked test streams), handle gracefully without hanging or failing (falling back to standard prompt or default behavior correctly).
- CRITICAL: Never add new top-level stdlib imports to `src/click/termui.py`. Import any modules (such as `select` or `sys`) lazily *inside* `confirm` or helper functions.

## Usage Example
```python
import click

# Automatically returns False after 2 seconds if no input is given
result = click.confirm("Continue?", default=False, timeout=2.0)
```
