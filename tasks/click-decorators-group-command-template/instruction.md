Implement support for default command creation templates and decorators on `click.Group` in `src/click/decorators.py`.

### Requirements

1. **API Addition / Modification**:
   - Update `click.Group.__init__` (or `click.group()`) or introduce `command_decorators` parameter on `Group` and `group()`. Specifically, `Group` accepts an optional keyword argument `command_decorators: t.Optional[t.Sequence[t.Callable[..., t.Any]]] = None`.
   - The `group()` decorator function must accept `command_decorators: t.Optional[t.Sequence[t.Callable[..., t.Any]]] = None` (along with any other valid group attributes) and forward it to the `Group` class (or handle it appropriately).

2. **Decorator Composition & Inheritance**:
   - When commands are added to a `Group` (via `@group.command(...)` or group command registration mechanisms, or when a command is created under a group template), any decorators specified in `command_decorators` are automatically applied to the command callback function prior to command instantiation.
   - **Nested Groups**: Child groups inherit parent group templates, and their own commands receive both parent and child group templates (parent decorators applied first, then child decorators, or appropriately composed).
   - **Explicit Overrides / Disabling**: Commands or sub-groups can explicitly opt out or disable template decorators (e.g., if a command overrides/disables or if conflicting parameter names/decorators need handling gracefully without crashing, or supporting an attribute/flag on the command or decorator).

3. **Constraints**:
   - Do NOT add new top-level stdlib imports to `src/click/decorators.py`.
   - Maintain 100% backwards compatibility with all existing click functionality and tests.
