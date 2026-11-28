Implement context teardown and cleanup registration hooks (`defer_cleanup`) on `click.Context` in `src/click/core.py`.

### Requirements

1. **Add `defer_cleanup` method to `Context`**:
   - Signature:
     ```python
     def defer_cleanup(
         self,
         callback: t.Callable[..., t.Any],
         *args: t.Any,
         **kwargs: t.Any,
     ) -> None:
     ```
   - Registers a callback function (along with optional positional `*args` and keyword `**kwargs`) to be executed when the context exits/tears down.
   - Cleanup callbacks **must** execute in **reverse order of registration (LIFO)**.
   - Cleanup callbacks must run during context exit (e.g., when exiting a `with ctx:` block, calling `ctx.close()`, or calling `ctx.exit()`).

2. **Exception Handling & Robustness**:
   - If one or more cleanup callbacks raise an exception during teardown, **all** remaining registered cleanup callbacks must still be executed.
   - If an exception was already active when context exit began (the primary exception passed to `__exit__`), cleanup callbacks should run, and the primary exception must propagate normally without being masked by any exception raised in a cleanup callback.

3. **Integration with `ExitStack` / `close`**:
   - Integrate `defer_cleanup` into `Context`'s existing exit/teardown mechanics (`_exit_stack` and `close()`). Note that when directly instantiating `click.Context(cli)`, the command is not automatically entered or executed unless the context is entered and the command is invoked; therefore, tests using `Context` directly should invoke the command or invoke `ctx.invoke()` / enter the context properly.

### Usage Example

```python
import click

@click.command()
@click.pass_context
def cli(ctx):
    ctx.defer_cleanup(print, "Cleaning up resource 1")
    ctx.defer_cleanup(print, "Cleaning up resource 2")
    print("Inside command")

# When running `cli()`, output will be:
# Inside command
# Cleaning up resource 2
# Cleaning up resource 1
```
