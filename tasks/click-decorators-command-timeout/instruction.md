Add a public execution timeout decorator function `timeout(seconds: float, error_message: str | None = None) -> t.Callable[[FC], FC]` in `src/click/decorators.py` and ensure it is exported correctly (making it available as `click.timeout`).

### Requirements and Specifications:
1. **Public API Signature**:
   - `click.timeout(seconds: float, error_message: str | None = None)`
   - Accepts either a command function (before `@click.command()`) or a `Command` object (after `@click.command()`), supporting decorator composition in any order.
   - If `error_message` is not provided or `None`, use the default error message `"Command execution timed out."`.

2. **Behavior**:
   - When the decorated command or function is invoked, its execution is bounded by the specified timeout in seconds.
   - If the execution completes within the timeout limit, its normal return value and behavior are preserved.
   - If execution exceeds `seconds`, a `ClickException` is raised with the given `error_message`.
   - Ensure proper cleanup of any background resources (such as threads or timers) upon command exit or timeout.
   - Lazy-import standard library modules like `threading` and `click.exceptions.ClickException` inside the implementation function to comply with Click's light-import rules.

3. **Edge Cases**:
   - Commands completing successfully well within the timeout threshold.
   - Raising `ClickException` with the correct error message when the timeout is exceeded.
   - Works correctly whether `@timeout` is placed above or below `@click.command()`.
