Add a custom value validator hook to `OptionParser` that allows CLI authors to validate parsed values before they're passed to commands. The validator can reject malformed values early in the parsing pipeline, providing better error messages than type conversion failures.

**Target file:** `src/click/parser.py`

**Public API additions:**

1. `OptionParser.add_validator(validator_func)` method:
   - Adds a validator function to the parser.
   - `validator_func` signature: `def validator_func(param_name: str, value: t.Any, param_type: str) -> str | None`
   - `param_name`: The destination name of the option/argument (the `dest` string).
   - `value`: The parsed value (string, tuple of strings, `UNSET`, `FLAG_NEEDS_VALUE`, etc.).
   - `param_type`: Either `"option"` or `"argument"`.
   - Returns `None` if validation passes, or a string error message if validation fails.
   - If validation fails, the parser must raise `BadOptionUsage` (for options) or `BadArgumentUsage` (for arguments) with the returned error message.
   - Validators are called in the order they were added, and the first failing validator stops processing.

2. `OptionParser.validate_value(param_name: str, value: t.Any, param_type: str)` method:
   - Internal method that runs all registered validators for the given `param_name` and `param_type`.
   - Raises `BadOptionUsage` or `BadArgumentUsage` with the validator's error message.
   - Called from `_Option.process` and `_Argument.process` just before storing the value in `state.opts`.

**Behavior:**
- Validators are stored as a list of callables on the `OptionParser` instance.
- When `_Option.process` or `_Argument.process` is about to store a value, they call `self.validate_value(...)`.
- If `value` is `UNSET` or `FLAG_NEEDS_VALUE`, validation is skipped (these are internal sentinels).
- If `value` is a tuple (for multi-value arguments/options), each element is validated individually (if the element is not `UNSET`).
- The `param_type` string is `"option"` for `_Option` and `"argument"` for `_Argument`.
- If a validator raises an exception (other than `BadOptionUsage`/`BadArgumentUsage`), it propagates unchanged.
- Multiple validators can be added; they run in registration order, first failure raises.

**Edge cases:**
- Validator modifies `value` in-place: The parser uses the original value; modifications are ignored (validators are for validation only).
- No validators: No performance impact, validation is skipped.
- Validator returns empty string `""`: Treated as a failure, raises with empty message (standard exception formatting will still show the param name).
- Validator returns a non-string: Raises `TypeError` (but we don't need to enforce; the exception message will show the repr).

**Examples:**

```python
import click
from click.testing import CliRunner

def validate_positive(param_name, value, param_type):
    if isinstance(value, str) and value.isdigit() and int(value) <= 0:
        return f"{param_name} must be positive"
    return None

@click.command()
@click.option("--count")
def cmd(count):
    click.echo(f"Count: {count}")

runner = CliRunner()
ctx = cmd.make_context(cmd.name, ["--count", "0"], None)
parser = ctx._parser  # internal attribute
parser.add_validator(validate_positive)
# Running the command will raise BadOptionUsage with message "count must be positive"
```

**Backwards compatibility:**
- Existing code without validators works unchanged.
- All 2,434 existing click tests must pass.
- No new top-level stdlib imports (lazy imports inside methods if needed).

**Implementation notes:**
- Add `self._validators: list[t.Callable[[str, t.Any, str], str | None]]` in `__init__`.
- In `_Option.process` and `_Argument.process`, before storing the value, call `self.validate_value(...)`.
- The `self` in `_Option` and `_Argument` is the `OptionParser` instance (accessible via `state`? Actually `_Option` and `_Argument` don't have a reference to the parser. They need to call back to the parser via `state`? Wait, `_Option.process` receives `state` which is `_ParsingState`. `_ParsingState` does not have a parser reference. So we need to pass the parser reference into `_Option` and `_Argument` during construction, or store it in `state`. The simplest is to add a `parser` attribute to `_ParsingState` set in `OptionParser.parse_args`. Then `_Option.process` can call `state.parser.validate_value(...)`.

**Changes:**
1. In `_ParsingState.__init__`, add optional `parser` argument.
2. In `OptionParser.parse_args`, pass `self` when creating `_ParsingState`.
3. Add `_validators` list and `add_validator` method to `OptionParser`.
4. Add `validate_value` method to `OptionParser`.
5. In `_Option.process` and `_Argument.process`, call `state.parser.validate_value(...)` before storing.

**Exception raising:**
- For options, raise `BadOptionUsage` with the validator's message.
- For arguments, raise `BadArgumentUsage` with the validator's message.
- The exception should be raised with the param name (dest) and the validator's message.

**Important:** Do not add any new top-level imports. Use local imports if needed.
