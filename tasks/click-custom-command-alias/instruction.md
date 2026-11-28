Implement command alias support for groups in Click `8.5.1`.

### Detailed Specification

1. **`Group.add_command(self, cmd: Command, name: str | None = None, aliases: Optional[Sequence[str]] = None) -> None`**:
   - Add an optional `aliases: cabc.Sequence[str] | None = None` parameter to `Group.add_command`.
   - Register any provided aliases so that invoking or looking up the subcommand via its alias works seamlessly.
   - Store aliases internally (e.g., on `Group._aliases`).
   - **Alias Collision Checks**:
     - Raise a `ValueError` if an alias or command name collides with an already registered command name or another existing alias in the group.

2. **`Group.group` and `Group.command` decorators**:
   - Accept an `aliases: cabc.Sequence[str] | None = None` keyword argument. Note that `click.decorators.command` and `click.decorators.group` do not natively take `aliases`, so `Group.command` and `Group.group` should pop `aliases` from `kwargs` (defaulting to `None`) before forwarding to `command(*args, **kwargs)` / `group(*args, **kwargs)`, and then call `self.add_command(cmd, aliases=aliases)` explicitly.

3. **`Group.get_command(self, ctx: Context, cmd_name: str) -> Command | None`**:
   - Must resolve both primary command names and any registered aliases. If `cmd_name` matches an alias or its normalized form, return the corresponding `Command`.

4. **`Group.list_commands(self, ctx: Context) -> list[str]`**:
   - Continues to return the primary subcommand names (sorted, matching existing behavior). Aliases should not duplicate primary names in `list_commands`.

5. **Help Output (`format_commands`) and Completion (`shell_complete`)**:
   - Help generation should continue to show the primary command name and its short help without duplicating or crashing.
   - Shell completion (`shell_complete` / `_complete_visible_commands`) should complete aliases as well as primary command names.

6. **Context Information / Meta**:
   - When a subcommand is invoked via an alias, `ctx.invoked_subcommand` should be set to the invoked name/alias used by the user, and `to_info_dict` / execution paths handle aliases correctly.

### Concrete Usage Example
```python
@click.group()
def cli():
    pass

@cli.command(aliases=["st", "stat"])
def status():
    click.echo("Status OK")
```
