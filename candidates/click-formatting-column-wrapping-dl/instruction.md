Implement multi-column definition list formatting support in `click.formatting.HelpFormatter`.

### Public API Specification
Add the following method to `HelpFormatter` in `src/click/formatting.py`:
- `HelpFormatter.write_multiculumn_dl(self, rows: t.Sequence[t.Tuple[str, str]], col_spacing: int = 4) -> None` (note the method name spelling `write_multiculumn_dl` as requested by the task API signature).

### Detailed Behavior & Edge Cases
1. **Input handling**: `rows` is a sequence of `(term, definition)` pairs. Handle empty sequences or single row inputs gracefully without errors.
2. **Column layout & wrapping**: Format definition list rows across multiple columns side-by-side or in structured tabular grids where appropriate, respecting current indentation and `self.width`.
3. **Spacing**: Use `col_spacing` (default: `4`) between columns.
4. **Edge cases**:
   - Empty term or definition strings (should format cleanly without failing).
   - Terminal width narrower than combined column requirements (should gracefully wrap or clamp).
5. **CRITICAL import restriction**: Never add new top-level standard library imports to `src/click/formatting.py`. Import any additional modules lazily inside `write_multiculumn_dl`.

### Usage Example
```python
formatter = HelpFormatter()
formatter.write_multiculumn_dl([
    ("foo", "Description one"),
    ("bar", "Description two"),
], col_spacing=4)
output = formatter.getvalue()
```
