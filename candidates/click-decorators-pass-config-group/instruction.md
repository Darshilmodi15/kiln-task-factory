# Harbor Task Specification: `click-decorators-pass-config-group`

## Overview
Add a specialized decorator shortcut `click.pass_config` that automatically retrieves and passes a designated group-level context object or configuration state to subcommand functions. This streamlines multi-command CLIs that share hierarchical configuration state across subcommands.

## Requirements & Public API
1. Implement `click.pass_config(f)` in `src/click/decorators.py` and export/expose it appropriately.
2. `pass_config` should find the parent group's configuration / context object (or walk up the context hierarchy to find an object associated with a group or context, or use `ctx.find_object` / parent context obj). Specifically, `pass_config` obtains the current context via `get_current_context()`, traverses or checks parent contexts (`ctx.parent`) to find the nearest non-root/group context object or falls back to `ctx.parent.obj` or `ctx.find_object` / `ctx.obj`.
   - More precisely, when a subcommand is invoked under a group, `ctx.parent` points to the group's context. `pass_config` should retrieve `ctx.parent.obj` if available, or search parent contexts for an object. If no parent context or parent object exists, it should raise a `RuntimeError` with a clear message (e.g., `"Managed to invoke callback without a parent group configuration object."` or similar).
3. Backwards compatibility must be strictly preserved. Do not add top-level stdlib imports to `src/click/*.py`.

## Concrete Usage Example
```python
import click

class Config:
    def __init__(self):
        self.verbose = False

@click.group()
@click.pass_context
def cli(ctx, verbose):
    ctx.obj = Config()
    ctx.obj.verbose = verbose

@cli.command()
@click.pass_config
def sync(config):
    click.echo(f"Verbose: {config.verbose}")
```
