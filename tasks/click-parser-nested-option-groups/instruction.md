Add support for nested option groups in the Click parser. This feature introduces two new classes:

1. `OptionGroup`: Represents a logical grouping of options that can be nested within other groups.
   - Constructor signature: `OptionGroup(name: str, help: str | None = None, parent: OptionGroup | None = None)`
   - Attributes:
     - `name`: Group identifier (required)
     - `help`: Optional description text
     - `parent`: Reference to parent group (None for root groups)
     - `children`: List of child groups (populated automatically)
     - `options`: Set of option destinations belonging to this group

2. `_OptionParser`: Add method `add_option_group(group: OptionGroup)` to register groups with the parser.

Behavior:
- When an option is added via `add_option()`, it gets associated with the current active group (if any)
- Groups form a hierarchy through the `parent` relationship
- Parser tracks all registered groups and their contained options
- Options can belong to at most one group
- Adding a group also implicitly adds all its ancestors
- Attempting to add an option that conflicts with one already in a different group raises `BadOptionUsage`
- Deep nesting beyond 100 levels raises `UsageError` to prevent infinite recursion

Edge Cases:
- Conflicting option names across different groups: raise `BadOptionUsage` with message "Option {name!r} is already defined in another group."
- Circular parent references: raise `ValueError` with message "Group hierarchy contains a cycle."
- Excessive nesting depth (>100): raise `UsageError` with message "Group nesting depth exceeds maximum of 100."
- Adding same group multiple times: no effect after first addition

Examples:
```python
@click.command()
@click.option('--verbose', is_flag=True)
def cli(verbose):
    pass

# Create nested groups
db_group = click.OptionGroup('Database')
conn_subgroup = click.OptionGroup('Connection', parent=db_group)

# Add groups to parser context
ctx = click.get_current_context()
ctx.parser.add_option_group(db_group)
ctx.parser.add_option_group(conn_subgroup)
```
