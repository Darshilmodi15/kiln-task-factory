Add support for the `deprecated` parameter to the `@click.command` and `@click.group` decorators in `src/click/decorators.py`.

### Requirements
1. **API Signature Update**:
   - `command(name=None, cls=None, deprecated=False, **attrs)`
   - `group(name=None, cls=None, deprecated=False, **attrs)` (and all its overloads/forwarding).
   - If `deprecated` is passed as a `bool` (e.g. `deprecated=True`) or a `str` (e.g. `deprecated="Use new-cmd instead"`):
     - Forward `deprecated` to the underlying command/group class instantiation (which already supports `deprecated` in Click core).
     - Ensure help text automatically reflects the deprecation status if help text is generated or updated, matching Click's standard core handling of deprecated commands.
2. **Backward Compatibility & Overloads**:
   - Update type overloads for `command` and `group` where necessary to accept `deprecated: bool | str = ...`.
   - Ensure all existing behavior remains unaffected.
   - Do NOT add any top-level stdlib imports to `src/click/decorators.py` (preserving light import checks).
