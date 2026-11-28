Implement the `Regexp` parameter type in `src/click/types.py` for string input validation against a regular expression.

### Requirements

1. **Class Definition**:
   - Add `class Regexp(ParamType[str]):` in `src/click/types.py`.
   - Its name attribute should be `"regexp"`.

2. **Constructor (`__init__`)**:
   - `def __init__(self, match: str | t.Pattern[str], message: str | None = None) -> None:`
   - Accepts either a string pattern or a pre-compiled regular expression pattern object (`typing.Pattern[str]`).
   - If a string pattern is provided, compile it using `re.compile(match)`.
   - Accepts an optional custom error message `message`. If `message` is not provided, use a sensible default error message, such as:
     `_("{value!r} is not a valid value.")` or format it appropriately. Specifically, if `message` is provided, it must support formatting with `{value}` (or `{value!r}` etc., or standard string formatting supporting `{value}` for the invalid value). If `message` is not provided, the default failure message should be:
     `_("{value!r} is not a valid value.")` or `_("{value!r} does not match the regular expression.")`. Let's use `_("{value!r} is not a valid value.")` or support `{value}` and `{value!r}` when formatting the custom or default message.
     More precisely:
     ```python
     if self.message is None:
         message = _("{value!r} is not a valid value.")
     else:
         message = self.message
     self.fail(message.format(value=value), param, ctx)
     ```

3. **Conversion (`convert`)**:
   - Validates the input value against the compiled regex using `.search()` or `.match()`? Wait, standard regex validation for parameter types typically checks if the pattern matches or searches. Let's use `pattern.search(value)` or `pattern.match(value)`? Standard regex parameter types (like in click-contrib or similar patterns, or click extensions) use `.search()` or `.match()`. Wait, let's check standard convention: usually `pattern.search(value)` or `pattern.match(value)`. Let's support full match or search? Wait, usually a regex validation parameter checks if the input matches (often via `pattern.search(value)` or `pattern.match(value)`, or checking if it matches the pattern). Let's use `pattern.search(value)` or `pattern.match(value)`? Wait, `re.search` checks anywhere in the string, whereas `re.match` checks from the start. To be flexible and robust, regex parameters usually use `pattern.search(value)` or require the whole string to match or search. Wait! Let's check typical usage: if someone passes `r"^\d+$"`, both work. But what if they pass `r"\d+"`? `pattern.search(value)` matches if the pattern appears anywhere, or should we use `pattern.search(value)`? Wait, let's check if `pattern.search(value)` is standard. Yes, `pattern.search(value)` or `pattern.match(value)` - actually, let's use `pattern.search(value)` (or `pattern.match(value)` if anchored, but `pattern.search(value)` is very standard for validation types). Wait, let's check if `pattern.search(value)` is used. Let's implement:
     ```python
     if not self.pattern.search(value):
         ...
     ```
     Wait, what if `value` is not a string? Convert `value` to string or check `isinstance(value, str)`? Since `ParamType` receives values, if `value` is already the converted type or string, convert via `str(value)` or ensure it's handled.

4. **Info Dict & Repr**:
   - `to_info_dict()` should return `{"match": self.pattern.pattern, **super().to_info_dict()}` (or similar).
   - `__repr__` should return something like `f"<Regexp {self.pattern.pattern!r}>"`.

5. **Shell Completion**:
   - Inherits default `shell_complete` returning `[]` (or custom if applicable, but default `ParamType` returns `[]`).

### Edge Cases
- **Compiled vs String Pattern**: Passing `re.compile(r"...")` vs `"..."`. Both must be correctly handled and stored as a compiled pattern.
- **Custom Error Message**: When `message` is provided (e.g. `"Value {value} is invalid"` or `"{value!r} must be alphanumeric"`), it should format correctly with `value`.
- **Imports**: Remember the critical click rule: **NEVER add new top-level stdlib imports** (like `import re`) to `src/click/types.py`. Import `re` **lazily** inside `__init__` or methods where it is used.
