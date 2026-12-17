Implement two new decorators in `src/click/decorators.py`: `before_command` and `after_command`. These decorators register hook functions that execute before and after the main command function respectively.

## API Specification:

### `before_command(callback)`
A decorator that registers a function to be called before the command's main function executes. 

**Parameters:**
- `callback`: A callable that takes `(ctx: Context)` as its only argument. It should not return a value that affects the command flow.

**Behavior:**
- The callback is executed immediately before the command function runs.
- If the callback raises an exception, the command function is not executed and the exception propagates.
- Multiple `before_command` decorators stack, executing in the order they were applied (first applied, first executed).

### `after_command(callback)`
A decorator that registers a function to be called after the command's main function executes.

**Parameters:**
- `callback`: A callable that takes `(ctx: Context, result: Any)` as arguments, where `result` is the return value of the command function. It should not return a modified result.

**Behavior:**
- The callback is executed after the command function completes successfully.
- If the callback raises an exception, it propagates and the original command result is lost.
- Multiple `after_command` decorators stack, executing in reverse order of application (last applied, first executed).

## Edge Cases:
1. Hook execution order with multiple decorators:
   - Before hooks: Execute in order of decoration (top-to-bottom)
   - After hooks: Execute in reverse order of decoration (bottom-to-top)
2. Exception handling in hook callbacks:
   - Exceptions in before hooks prevent command execution
   - Exceptions in after hooks override successful command completion
3. Hooks with return values:
   - Return values from hooks are ignored
   - After hooks receive the command's return value but cannot modify it

## Usage Examples:
```python
@click.command()
@click.before_command(lambda ctx: print("Before command"))
@click.after_command(lambda ctx, result: print(f"After command with result: {result}"))
def cli():
    print("Inside command")
    return "success"

# Output when running cli():
# Before command
# Inside command
# After command with result: success
```

The implementation must preserve backward compatibility and not affect existing functionality. The decorators should work with both simple commands and grouped commands.
