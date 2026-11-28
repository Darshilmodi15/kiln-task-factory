Implement the `conflict_group` feature for `click.Option` in `src/click/core.py`.

### Specifications & Requirements
1. **API Signature**:
   - `Option.__init__(..., conflict_group: Optional[str] = None)`: Add an optional `conflict_group: str | None = None` parameter to `click.Option`. Store it as `self.conflict_group`.
2. **Validation Behavior**:
   - During argument parsing / parameter value processing (or in `Command.invoke` / parameter processing flow where options are fully evaluated), if more than one option belonging to the *same* `conflict_group` is supplied by the user on the command line (i.e. explicitly passed or provided via non-default sources), raise a `UsageError`.
   - **Edge Case: Defaults vs. Explicit Input**: Options that only receive values because of their default values (or when no explicit user input was supplied for those options) must **not** trigger conflict group validation errors. Only consider an option "supplied" in the conflict group if the user provided it (or its source indicates it was given by the user, environment variable, etc. other than a pure fallback default; specifically, check if the source/value was explicitly given or check against default values).
   - **Error Message**: Raise `UsageError` with a clear message indicating a conflict between the options (e.g. mentioning that options in the conflict group cannot be used together).
3. **Backwards Compatibility**:
   - All existing tests in Click 8.5.1 must continue to pass.
   - Do not add top-level stdlib imports to `src/click/core.py`.
