Implement the `Regexp` parameter type in `src/click/types.py` for validating string inputs against a regular expression.

### Requirements

1. **Target Module & Constraints**:
   - Implement the changes in `src/click/types.py`.
   - **Constraint**: Do not add new top-level standard library imports (such as `import re`) to `src/click/types.py`. Import required modules lazily inside methods where needed.

2. **Class Definition & Attributes**:
   - Define `class Regexp(ParamType[str]):`.
   - Set class attribute `name = "regexp"`.
   - Declare instance attributes `pattern: t.Pattern[str]` and `message: str | None`.

3. **Constructor (`__init__`)**:
   - Signature: `def __init__(self, match: str | t.Pattern[str], message: str | None = None) -> None:`
   - Accept either a string pattern or a pre-compiled regular expression pattern object (`typing.Pattern[str]`).
   - If `match` is a string, compile it into a pattern object; otherwise, store the pattern object directly.
   - Store the custom error message parameter (if provided) in `self.message`.

4. **Conversion (`convert`)**:
   - Signature: `def convert(self, value: t.Any, param: Parameter | None, ctx: Context | None) -> str:`
   - Convert the input `value` to a string and validate it against `self.pattern` (performing an unanchored search).
   - If validation fails:
     - If no custom message was provided, use the default error message: `_("{value!r} is not a valid value.")`.
     - Otherwise, use the custom message.
     - Format the message using `.format(value=value)` and invoke `self.fail()` with the formatted message, parameter, and context.
   - Return the converted string upon successful validation.

5. **Info Dictionary (`to_info_dict`)**:
   - Signature: `def to_info_dict(self) -> RegexpInfoDict:`
   - Return a dictionary containing `"match": self.pattern.pattern` merged with `**super().to_info_dict()`.

6. **Representation (`__repr__`)**:
   - Signature: `def __repr__(self) -> str:`
   - Return the string representation formatted as `f"<Regexp {self.pattern.pattern!r}>"`.
