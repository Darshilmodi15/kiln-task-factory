Implement support for a custom indentation character or string in `click.formatting.HelpFormatter`.

### Requirements

1. **API Signature & Attribute Update**:
   - Update `HelpFormatter.__init__` to accept an optional `indent_char: str = " "` parameter:
     ```python
     def __init__(
         self,
         indent_increment: int = 2,
         width: int | None = None,
         max_width: int | None = None,
         indent_char: str = " ",
     ) -> None:
     ```
   - Store `self.indent_char = indent_char if indent_char != "" else " "` on the `HelpFormatter` instance.

2. **Indentation Generation**:
   - Replace spaces used for indentation throughout `HelpFormatter` methods (`write_usage`, `write_heading`, `write_text`, `write_dl`) with `self.indent_char * self.current_indent` (or appropriate level calculation).
   - Ensure right-aligned formatting like `f"{'':>{self.current_indent}}"` is replaced with `self.indent_char * self.current_indent` so that custom non-space indent strings (such as `"--"` or `"\t"` or `"*"` ) are rendered correctly without being padded by spaces.

3. **Edge Cases**:
   - Multi-character string as `indent_char` (e.g. `indent_char="--"` or `indent_char="\t"`).
   - Zero-width or empty string `indent_char` fallback to `" "`.
