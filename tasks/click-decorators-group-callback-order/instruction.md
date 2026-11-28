Implement the `invoke_without_command_order` parameter on `click.group` and `click.Group` to control whether a group callback runs before or after subcommand execution when `invoke_without_command=True`.

### Requirements & Behavior:
1. **`click.Group.__init__`**:
   - Add parameter `invoke_without_command_order: str = "before"`.
   - If `invoke_without_command_order` is not one of `"before"` or `"after"`, raise a `ValueError`.
   - Store `self.invoke_without_command_order = invoke_without_command_order`.

2. **`click.group` decorator**:
   - Add parameter `invoke_without_command_order: str = "before"` (passed along via `**attrs` to `Group`).

3. **Execution Order (`Group.invoke`)**:
   - When `invoke_without_command=False` (or when a subcommand is provided and executed normally), `Group.invoke` behaves as before (group callback runs first via `super().invoke(ctx)`, then subcommand).
   - When `invoke_without_command=True` and no subcommand is given:
     - If `invoke_without_command_order == "before"`, the group callback runs first, then the result callback.
     - If `invoke_without_command_order == "after"`, the group callback runs *after* subcommand parsing/dispatch logic completes (in this case, since no subcommand was given, execution of the group callback happens after the check for missing commands/subcommands, replacing or happening when the group callback would have executed). Specifically, when `invoke_without_command=True` and no subcommand is given with `invoke_without_command_order="after"`:
       - The group parses options/args (`super().invoke(ctx)`).
       - Since no subcommand is provided, instead of running the group callback before, it skips subcommand invocation and executes the group callback *after* (or rather, the group callback is invoked after the invocation flow determines no subcommand is present, or equivalently: `super().invoke(ctx)` executes the callback, so we can adjust how `invoke()` handles `invoke_without_command`).
       - Let's make sure the exact semantics for `invoke_without_command_order`:
         - `"before"` (default): group callback runs when `super().invoke(ctx)` is called inside the `if not ctx._protected_args:` block.
         - `"after"`: when `invoke_without_command` is active and no subcommand is given, `super().invoke(ctx)` (which runs the group callback) should be invoked *after* checking/handling the missing command or at the end of the invocation flow when no subcommand is present.
         - Wait, let's look at how `Group.invoke` currently handles `invoke_without_command`:
           ```python
           if not ctx._protected_args:
               if self.invoke_without_command:
                   with ctx:
                       rv = super().invoke(ctx)
                       return _process_result([] if self.chain else rv)
               ctx.fail(_("Missing command."))
           ```
           If `invoke_without_command_order == "after"` and `not ctx._protected_args`:
           - When should the group callback run? After subcommand completion! But when no subcommand is given, what does "after subcommand completes successfully" mean? It means the group options parse successfully, and instead of running the group callback before any subcommand attempt, it runs as the terminal action (or after the check). Wait, if `invoke_without_command_order == "after"`, when a subcommand *is* given, does the group callback run after the subcommand?
           - Let's check Click's standard behavior: normally when a subcommand *is* given, `super().invoke(ctx)` runs the group callback (which parses group options), and then the subcommand runs. When `invoke_without_command` is True and no subcommand is given, `super().invoke(ctx)` runs the group callback.
           - Therefore:
             - With `invoke_without_command_order="before"` (default): group callback runs *before* subcommand execution (or when invoked without command, runs before result processing).
             - With `invoke_without_command_order="after"`: when a subcommand is executed, does the group callback run *after* the subcommand? Or does `invoke_without_command_order` specifically apply when `invoke_without_command=True`?
             - The proposal title & summary state:
               - Title: `Add invoke_without_command_order configuration decorator parameter for group callbacks`
               - Summary: `Allows group decorators to specify whether a group callback runs before or after subcommand execution when invoke_without_command is active.`
               - Edge cases:
                 - `invoke_without_command='before'` executes group callback prior to subcommand dispatch (default)
                 - `invoke_without_command='after'` executes group callback after subcommand completes successfully
                 - Invalid order strings raise a ValueError during group construction
           - Wait! Read that edge case carefully:
             - `"invoke_without_command='after' executes group callback after subcommand completes successfully"` (Wait, or when `invoke_without_command` is active and subcommand runs, or when invoked without command? Wait, when `invoke_without_command` is active, if a subcommand *is* given, does the group callback run after the subcommand? Or when no subcommand is given with `invoke_without_command=True`, does it run after? Wait, let's re-read: "Allows group decorators to specify whether a group callback runs before or after subcommand execution when invoke_without_command is active.")
             - Let's support both scenarios gracefully:
               - When a subcommand is executed while `invoke_without_command=True`: normally the group callback (`super().invoke(ctx)`) runs *before* the subcommand. With `invoke_without_command_order='after'`, the group callback runs *after* the subcommand completes successfully!
               - When no subcommand is given and `invoke_without_command=True`:
                 - If `invoke_without_command_order='before'`, group callback runs at the start.
                 - If `invoke_without_command_order='after'`, group callback runs after (which is the main action when no subcommand is given).
               - Let's check how `Group.invoke` runs:
                 - If a subcommand is run:
                   ```python
                   with ctx:
                       cmd_name, cmd, args = self.resolve_command(ctx, args)
                       assert cmd is not None
                       ctx.invoked_subcommand = cmd_name
                       if self.invoke_without_command and self.invoke_without_command_order == "after":
                           sub_ctx = cmd.make_context(cmd_name, args, parent=ctx)
                           with sub_ctx:
                               sub_rv = sub_ctx.command.invoke(sub_ctx)
                           rv = super().invoke(ctx)
                           return _process_result(rv)
                       else:
                           super().invoke(ctx)
                           sub_ctx = cmd.make_context(cmd_name, args, parent=ctx)
                           with sub_ctx:
                               return _process_result(sub_ctx.command.invoke(sub_ctx))
                   ```
                 - What about chain mode with `invoke_without_command_order == "after"`?
                   If `self.chain` and `invoke_without_command` and `invoke_without_command_order == "after"` and subcommands are executed: run subcommands first, then `super().invoke(ctx)`. If no subcommands are given (i.e. `not args`), `super().invoke(ctx)` runs.
                 - What if no subcommand is given and `invoke_without_command=True`?
                   If `invoke_without_command_order == "before"`, `super().invoke(ctx)` runs first, then `_process_result(rv)`.
                   If `invoke_without_command_order == "after"`, `super().invoke(ctx)` runs, and since no subcommand ran, it executes `super().invoke(ctx)` (which is the group callback).

### Examples:
```python
@click.group(invoke_without_command=True, invoke_without_command_order="after")
@click.pass_context
def cli(ctx):
    click.echo("group callback")

@cli.command()
def sub():
    click.echo("sub command")
```
