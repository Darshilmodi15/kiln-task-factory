Add support for custom positional argument validation hooks to the `_OptionParser` class in Click. This enables developers to register validator functions that run during argument parsing to enforce complex rules on positional arguments before command execution.

## Requirements

Modify `src/click/parser.py` to:

1. Add a new method `add_positional_validator` to the `_OptionParser` class with signature:
   ```python
   def add_positional_validator(
       self, 
       validator: Callable[[List[str]], bool], 
       error_message: str
   ) -> None
   ```

2. Store validators in a new instance variable `_positional_validators` as a list of tuples `(validator, error_message)`

3. Execute all registered validators during `_process_args_for_args` after unpacking arguments but before processing them. Each validator receives the complete list of positional arguments (`state.largs + state.rargs`).

4. Handle validation failures:
   - If a validator returns `False`, raise `BadArgumentUsage` with the provided `error_message`
   - If a validator raises any exception, propagate it as-is
   - Validators are executed in registration order and stop at first failure

5. Handle edge cases:
   - Empty argument list passed to validators when no positional args exist
   - Multiple validators - all must pass or first failure stops processing
   - Validator raising exception instead of returning False

## Usage Example

```python
import click

def validate_even_count(args):
    return len(args) % 2 == 0

@click.command()
@click.argument('items', nargs=-1)
def cmd(items):
    click.echo(f"Items: {list(items)}")

# Add validator to ensure even number of positional arguments
parser = cmd.make_parser(None)
parser.add_positional_validator(validate_even_count, "Must provide an even number of items")

# This would succeed: cmd("a", "b", "c", "d") 
# This would fail: cmd("a", "b", "c")
```

## Backwards Compatibility

- Existing code without validators continues to work unchanged
- No changes to public API signatures outside the new method
- All existing tests must continue to pass
- No new top-level imports in `src/click/*.py`
