Implement a fallback command handler for unknown subcommands in `click.Group`.

### Requirements

1. **API Signature**:
   Update `click.Group.__init__` to accept an optional parameter `fallback_command`:
   ```python
   def __init__(
       self,
       *args: t.Any,
       fallback_command: t.Callable[..., t.Any] | None = None,
       **kwargs: t.Any,
   ) -> None:
   ```
   Store it on the instance as `self.fallback_command`.

2. **Behavior**:
   - When an unrecognized subcommand is invoked on a `Group`, instead of immediately raising `NoSuchCommand`, check if `self.fallback_command` is set.
   - If `fallback_command` is provided, `resolve_command` should return a special tuple or handle the fallback invocation. Specifically, when `cmd` is not found, rather than raising `NoSuchCommand`, `resolve_command` (or its caller in `invoke`) should delegate to `fallback_command`.
   - Let's specify the exact integration point in `Group`:
     - In `resolve_command`, when `cmd is None` and not `ctx.resilient_parsing`, if `_split_opt(cmd_name)[0]` is true, options like `--help` still trigger normal option parsing.
     - Otherwise, if `self.fallback_command` is set, `resolve_command` can return `(cmd_name, None, args)` or handle it appropriately so `invoke` executes `fallback_command`.
     - Specifically, if `fallback_command` is set, `resolve_command` can treat the unrecognized command name and its remaining arguments as positional tokens passed to the fallback handler.
     - When `fallback_command` is invoked during `Group.invoke(ctx)`:
       - The fallback function receives the context (`ctx`) and the list of unrecognized tokens (starting with `cmd_name` and followed by any remaining args). That is: `fallback_command(ctx, [cmd_name, *args])` or called via `ctx.invoke(self.fallback_command, [cmd_name, *args])`.
       - Standard help output, registered subcommands, options, and shell completions must remain fully intact and unaffected.
       - If `fallback_command` returns a value, `invoke` should process it through `_process_result` just like regular group/subcommand returns.

3. **Concrete Usage Example**:
   ```python
   @click.group(fallback_command=lambda ctx, args: click.echo(f"Unknown command tokens: {args}"))
   def cli():
       pass

   @cli.command()
   def hello():
       click.echo("Hello!")
   ```
