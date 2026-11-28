# Task: Add visual section divider support to `HelpFormatter`

## Overview
Enable CLI developers to write clean horizontal rules or custom section dividers into help output via new `HelpFormatter` methods.

## Specification

### 1. `HelpFormatter.write_divider`
Add the method `write_divider` to `HelpFormatter` in `src/click/formatting.py`:
```python
def write_divider(self, char: str = "-", width: int | None = None) -> None:
    ...
```

#### Behavior & Formatting:
- **Indentation**: The divider must be indented by `self.current_indent` spaces.
- **Width Calculation**:
  - If `width` parameter is provided and not `None`, use it as the target display width of the divider line (excluding indentation).
  - If `width` is `None`, use the available width, which is `self.width - self.current_indent`. Ensure width is at least `1`.
- **Character Repetition**:
  - The divider line is constructed by repeating `char` to fill the target width.
  - Since `char` can have multi-byte or multi-character visual length (measured using `term_len(char)`), repeat `char` such that the total visible width approaches or matches the target width. Specifically, if `char` has a `term_len` of `L`, and target width is `W`, generate approximately `W // L` repetitions, or repeat and truncate/pad accurately based on visual length.
  - *Edge case*: If `char` has `term_len(char) == 0`, fall back to `"-"`.
- **Trailing Newline**: End the written divider line with a newline (`"\n"`).
- **Spacing / Integration**: Like `write_heading` or `write_text`, it writes directly into `self.buffer`.

### 2. Edge Cases & Error Handling
- **Terminal Width Smaller than Divider Width**: If `self.width - self.current_indent` or requested `width` is smaller than 1, ensure at least 1 character is printed.
- **Unicode / Multibyte Characters**: Correctly handle emoji or multi-column unicode characters for `char` using `term_len`.
- **Interleaving**: Works seamlessly when called inside or outside `section` blocks or nested indentations.

### 3. Usage Example
```python
formatter = HelpFormatter(width=40)
formatter.write_heading("Options")
formatter.write_divider("-")
formatter.write_text("Some options here.")
print(formatter.getvalue())
```
Output:
```
Options:
----------------------------------------
Some options here.
```
