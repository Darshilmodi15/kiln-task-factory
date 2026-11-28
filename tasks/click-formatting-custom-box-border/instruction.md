Add the `write_box` method to `click.HelpFormatter` in `src/click/formatting.py` to enable rendering boxed sections (useful for warnings, notes, or deprecation announcements) in command help output.

### Specifications

1. **Method Signature**:
   ```python
   def write_box(self, text: str, width: int | None = None) -> None:
   ```

2. **Behavior & Layout**:
   - Takes a `text` string (which may contain multiple paragraphs and newlines) and wraps it so that it fits inside an ASCII/Unicode boxed border.
   - Respects the current indentation (`self.current_indent`), prefixing each line of the box with ` " " * self.current_indent`.
   - If `width` is not specified (`None`), the inner text wrapping width is determined by taking `self.width - self.current_indent - 4` (accounting for left indentation, left border `| `, right border ` |`, plus padding). Ensure the inner width is at least `10` characters.
   - If `width` is explicitly provided as an integer, use it as the inner text content width.
   - **Box formatting**:
     - Top border: `+` followed by `"-" * (inner_width + 2)` followed by `+`
     - Content lines: `| ` followed by each wrapped line padded with spaces on the right to match `inner_width` visible characters (using `term_len`), followed by ` |`
     - Bottom border: `+` followed by `"-" * (inner_width + 2)` followed by `+`
     - Each line in the buffer (including top border, content lines, bottom border) is preceded by the current indentation spaces and terminated with `\n`.
   - **Edge Cases**:
     - Empty or whitespace-only `text`: Still renders a valid empty box with an inner width based on computed width (or explicit width).
     - Terminal width constraints smaller than boxed text: Clamps or wraps correctly using `wrap_text`.

3. **Constraints**:
   - Do not add top-level stdlib imports to `src/click/formatting.py`.
   - Preserve backwards compatibility for all existing click functionality and tests.

### Usage Example

```python
formatter = click.HelpFormatter(width=40)
formatter.write_box("Warning: This command is deprecated.")
print(formatter.getvalue())
```
Output:
```text
+------------------------------------+
| Warning: This command is           |
| deprecated.                        |
+------------------------------------+
```
