===INSTRUCTION
Implement the `invoke_without_command_order` parameter on `click.Group` and the `click.group` decorator to control whether a group callback runs before or after subcommand execution when `invoke_without_command` is enabled.

### Detailed Requirements & API Specification

1. **`click.Group.__init__`** (`src/click/core.py`):
   - Add parameter `invoke_without_command_order: str = "before"` to the `Group.__init__` method signature.
   - Validate that `invoke_without_command_order` is either `"before"` or `"after"` (case-sensitive check against `{"before", "after"}`). If an invalid value is provided, raise a `ValueError` (with message `"invoke_without_command_order must be 'before' or 'after'."`).
   - Store the value on `self.invoke_without_command_order`.

2. **`click.group` Decorator** (`src/click/core.py`):
   - Ensure the `group` decorator (which accepts class/constructor kwargs or uses `cls=Group`) passes `invoke_without_command_order` through via `**attrs` to the `Group` constructor.

3. **Execution Flow and Ordering (`Group.invoke`)**:
   - **Non-chain mode (`chain=False`) with a subcommand**:
     - When `invoke_without_command=True` and `invoke_without_command_order="after"` and a subcommand is invoked, the subcommand runs *first*, and the group callback (`super().invoke(ctx)`) runs *after* the subcommand completes successfully. The return value processed and returned is the subcommand's return value.
     - Otherwise (default `"before"` or when `invoke_without_command=False`), the group callback runs before the subcommand.
   - **Chain mode (`chain=True`)**:
     - When `invoke_without_command=True` and `invoke_without_command_order="after"` and subcommands are provided, all subcommands execute first within the context block, and then the group callback (`super().invoke(ctx)`) runs *after* the chain of subcommands completes.
     - Otherwise, the group callback runs before the chain of subcommands.

### Examples

```python
import click

@click.group(invoke_without_command=True, invoke_without_command_order="after")
@click.pass_context
def cli(ctx):
    click.echo("Group callback")

@cli.command()
def sub():
    click.echo("Subcommand")

if __name__ == "__main__":
    cli()
```

*Note:* Do not add new top-level standard library imports to `src/click/*.py` if lazy imports or existing modules suffice.
===END===
