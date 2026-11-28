Modify `src/click/core.py` to add a fallback command handler for unknown subcommands in `click.Group`. Do not add new top-level standard library imports to `src/click/*.py`; import any additional modules lazily inside functions or methods if needed.

### Public API Specification

1. **`click.Group.__init__`**:
   Accept an optional `fallback_command` parameter:
   ```python
   def __init__(
       *args: t.Any,
       fallback_command: t.Callable[..., t.Any] | None = None,
       **kwargs: t.Any,
   ) -> None:
   ```
   Store this callable on the instance as `self.fallback_command`. Declare `fallback_command: t.Callable[..., t.Any] | None` as a class attribute on `Group`.

2. **Behavior**:
   - In subcommand resolution, when an unknown subcommand name is encountered outside of resilient parsing, check if a fallback command is configured on the group. If so, permit the resolution to proceed by returning a representation indicating a missing command while preserving remaining arguments. Otherwise, raise `NoSuchCommand`.
   - During group invocation, if subcommand resolution yields a missing command and a fallback command is configured, register the unrecognized token as the invoked subcommand, perform standard invocation setup, and execute the fallback command with the subcommand name and remaining arguments passed as arguments, processing its result through the standard result processing pipeline.
   - Standard help outputs, registered subcommands, options, and shell completions remain fully functional and unaffected.
