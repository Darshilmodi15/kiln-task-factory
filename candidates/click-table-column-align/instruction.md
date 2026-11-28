# Harbor Task: Add Column Alignment and Width Constraints to HelpFormatter

## Overview
Enhance `HelpFormatter.write_dl` in `src/click/formatting.py` to support explicit column width constraints and alignment options (`align` parameter: `'left'`, `'right'`, or `'center'`) for advanced layout formatting.

## Specification

### Method Signature
Update `HelpFormatter.write_dl` in `src/click/formatting.py`:
```python
def write_dl(
    self,
    rows: cabc.Iterable[tuple[str, str]],
    col_max: int = 30,
    col_spacing: int = 2,
    align: str = "left",
) -> None:
```

### Parameters & Behavior
- `rows`: A sequence of 2-item tuples `(term, description)`. If `len(widths) != 2`, raise `TypeError("Expected two columns for definition list")`.
- `col_max`: The maximum width allocated for the first column (the term).
- `col_spacing`: The number of spaces between the first and second column.
- `align`: Alignment of the first column text within its allocated width (`col_max`). Valid options are `'left'` (default), `'right'`, and `'center'`. If an invalid alignment option is passed, raise a `ValueError`.
- **Width constraints & Wrapping**:
  - The first column allocated width before spacing is `term_width = min(widths[0], col_max)`.
  - The total offset for the second column is `first_col = term_width + col_spacing`.
  - When a row has an empty second column (`not second`), it should be rendered on its own line without trailing spaces, exactly preserving existing Click behavior for empty/undocumented arguments and options.
  - When a term's length (`term_len(first)`) does not exceed `term_width`, it is formatted according to `align` (`'left'`, `'right'`, or `'center'`) within `term_width` spaces, followed by `col_spacing` spaces.
  - If a term's length (`term_len(first)`) exceeds `term_width`, it behaves as before (renders on its own line followed by the description on the next line indented properly).
  - Multi-line descriptions or wrapped description text align correctly with the second column indentation across all rows.

### Edge Cases
1. **Empty row sequences or single-column fallback / invalid columns**: Raises `TypeError("Expected two columns for definition list")` if columns != 2.
2. **Very long primary column strings exceeding `col_max`**: Handled cleanly without crashing or misaligning subsequent rows.
3. **Multi-line description text with right or center alignment**: Renders cleanly respecting current indentation and column spacing.

### Usage Example
```python
formatter = HelpFormatter()
formatter.write_dl([("-v, --verbose", "Enable verbose mode."), ("-q, --quiet", "Suppress output.")], col_max=20, align="right")
print(formatter.getvalue())
```

---
