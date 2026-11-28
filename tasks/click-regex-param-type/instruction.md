Implement the `Regexp` parameter type in `src/click/types.py` for validating string input against a regular expression.

### Requirements

1. **Class Definition & Attributes**:
   - Define `class Regexp(ParamType[str]):` in `src/click/types.py`.
   - Set the class attribute `name = "regexp"`.
   - Declare instance attributes `pattern: t.Pattern[str]` and `message: str | None`.
   - **Important**: Do not add new top-level standard library imports (such as `import re`) to `src/click/types.py`. Import required modules lazily inside methods where they are used.

2. **Constructor (`__init__`)**:
   - Signature: `def __init__(self, match: str | t.Pattern[str], message: str | None = None) -> None:`
   - Accept either a string pattern or a pre-compiled regular expression pattern object (`typing.Pattern[str]`).
   - If `match` is a `str`, compile it using `re.compile(match)` and assign it to `self.pattern`. Otherwise, assign `match` directly to `self.pattern`.
   - Store the custom error message parameter in `self.message`.

3. **Conversion (`convert`)**:
   - Signature: `def convert(self, value: t.Any, param: Parameter | None, ctx: Context | None) -> str:`
   - Convert the input `value` to a string via `str_value = str(value)`.
   - Validate `str_value` against `self.pattern` using `self.pattern.search(str_value)`.
   - If the search fails:
     - If `self.message` is `None`, use the default error message: `_("{value!r} is not a valid value.")`.
     - Otherwise, use `self.message`.
     - Format the message using `.format(value=value)` and invoke `self.fail(message.format(value=value), param, ctx)`.
   - Return `str_value` upon successful validation.

4. **Info Dictionary (`to_info_dict`)**:
   - Signature: `def to_info_dict(self) -> RegexpInfoDict:`
   - Return a dictionary containing `"match": self.pattern.pattern` merged with `**super().to_info_dict()`.

5. **Representation (`__repr__`)**:
   - Signature: `def __repr__(self) -> str:`
   - Return the string representation formatted as `f"<Regexp {self.pattern.pattern!r}>"`.
