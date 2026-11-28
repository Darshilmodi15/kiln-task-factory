Implement a fallback command handler for unknown subcommands in `click.Group`.

### Requirements

1. **File Modification**:
   Modify `src/click/core.py`. Do not add new top-level standard library imports to `src/click/*.py`; import any additional modules lazily inside functions or methods if needed.

2. **API Signature**:
   Update `click.Group.__init__` to accept an optional parameter `fallback_command`:
   ```python
   def __init__(
       self,
       *args: t.Any,
       fallback_command: t.Callable[..., t.Any] | None = None,
       **kwargs: t.Any,
   ) -> None:
   ```
   Store it on the instance as `self.fallback_command`. Also declare `fallback_command: t.Callable[..., t.Any] | None` as a class attribute on `Group`.

3. **Behavior**:
   - In `Group.resolve_command(ctx, args)`:
     - When `cmd is None` and `not ctx.resilient_parsing`:
       - If `_split_opt(cmd_name)[0]` is true, `self.parse_args(ctx, args)` is executed first.
       - If `self.fallback_command is not None`, return `(cmd_name, None, args[1:])`.
       - Otherwise, raise `NoSuchCommand(cmd_name, possibilities=self.commands, ctx=ctx)`.
   - In `Group.invoke(ctx)`:
     - After calling `cmd_name, cmd, args = self.resolve_command(ctx, args)`, check if `cmd is None`.
     - If `cmd is None` and `self.fallback_command is not None`:
       - Set `ctx.invoked_subcommand = cmd_name`.
       - Call `super().invoke(ctx)`.
       - Return `_process_result(ctx.invoke(self.fallback_command, ctx, [cmd_name, *args]))`.
     - Otherwise, proceed with the standard assertion `assert cmd is not None`, set `ctx.invoked_subcommand = cmd_name`, call `super().invoke(ctx)`, and continue with regular command execution flow.
   - Standard help output, registered subcommands, options, and shell completions remain fully intact and unaffected.
