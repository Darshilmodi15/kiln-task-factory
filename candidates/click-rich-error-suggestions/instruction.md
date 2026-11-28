Implement fuzzy-matching parameter suggestions in `BadParameter` exceptions within `src/click/exceptions.py`.

### Requirements

1. **`BadParameter` Signature & Behavior**:
   Update `BadParameter.__init__` to accept an optional `suggestions` parameter:
   ```python
   def __init__(
       self,
       message: str,
       ctx: Context | None = None,
       param: Parameter | None = None,
       param_hint: cabc.Sequence[str] | str | None = None,
       suggestions: cabc.Iterable[str] | None = None,
   ) -> None:
   ```
   If explicit `suggestions` are not provided, but `param` has a type with `.choices` (such as `click.Choice`), automatically use those choices (converting them to strings using `str(c)` if necessary).
   When `suggestions` (or choices) are available, use `difflib.get_close_matches` against a query extracted from the error message or parameter value. Specifically, extract quoted tokens or words from `message`, or if `param` has a value being validated (like `param.value`), find close matches against that value or message token. To ensure robustness with `click.Choice` error messages (e.g. `'rd' is not one of 'red', 'green', 'blue'`), when `message` contains a single-quoted invalid value at the beginning or after words like `is not one of`, extract that quoted value as the query for `get_close_matches`.

2. **Formatting**:
   When `BadParameter` has matched suggestions (`self.suggestions`), `format_message()` should append the formatted suggestion suffix using `_format_possibilities(self.suggestions)`, matching the behavior of `NoSuchOption`.

3. **Lazy Imports**:
   Do NOT add top-level imports of `difflib` or other stdlib modules to `src/click/exceptions.py`. Import `get_close_matches` lazily inside methods/constructors.

4. **Backwards Compatibility**:
   Ensure all existing click tests (including `test_choice_usage_rendering`) continue to pass without modification. Note that `click.Choice` types already format their own error message listing choices; when `suggestions` are computed for `Choice`, ensure we only show close matches (or avoid duplicating choice lists if desired, or let `_format_possibilities` append "Did you mean 'red'?"). Wait, looking at `test_choice_usage_rendering`, `click.Choice` raises `BadParameter` with a message like `'rd' is not one of 'red', 'green', 'blue'`. If `BadParameter` automatically populates suggestions from `param.type.choices`, it will produce "Did you mean 'red'?" which matched our test expectation!
