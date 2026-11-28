Implement the conditional option dependency validation feature for `click.Option` in `src/click/core.py`.

### Requirements

1. **API Signature Update**:
   Update `click.Option.__init__` to accept an optional `requires: t.Optional[t.Sequence[str]] = None` parameter. Store it as `self.requires = requires` (or a tuple/list of strings representing option names or Python names that are required when this option is specified).

2. **Validation Behavior**:
   When an option configured with `requires` is specified on the command line (or via environment variables / defaults where appropriate, but crucially when the option has a value other than its default or unset state), validate that each option specified in `requires` is also present (i.e. specified or present with a non-default value, or present in `ctx.params`).
   Specifically:
   - During command invocation (or parameter value consumption / post-processing validation, such as in `full_process_value` or `consume_value` or `Command.parse_args`), if an option with `requires` is active (its value is provided and not equal to its default/unset value, or simply present in parsed params depending on whether it was explicitly given), check if the required dependent options are present.
   - Wait, let's be precise about when an option is considered "specified" and when its required dependencies are considered satisfied:
     - An option is "specified" or active if the user provided it or its value is non-default (or if it's present in `ctx.params` with a value different from its default/unset value).
     - For each required option name in `requires` (e.g. referencing option Python names or dest names, such as `"other_opt"` or `"other-opt"` which maps to Python identifiers or parameter names): check if that required option has a value in `ctx.params` (or `opts` mapping) that is present and not equal to its default value (or simply present and truthy / non-default).
     - Raise a helpful `UsageError` (or `BadParameter`) if a required option is missing or set to its default value when the dependent option is specified.
     - Error message format: should be informative, mentioning that option `--foo` (or `foo`) requires `--bar` (or `bar`), or using standard click error formatting. For instance: `UsageError(f"Option {self.get_error_hint(ctx)} requires option {req_hint}.")` or similar clear error message.

3. **Edge Cases**:
   - Required option is specified but set to its default value: considered missing / unsatisfied, raising `UsageError`.
   - Multiple dependent options specified in a chain (`requires=['a', 'b']`).
   - None-valued or flag options interacting with requirements.
