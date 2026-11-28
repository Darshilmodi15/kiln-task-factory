Implement the `wrap_term: bool = False` parameter on `HelpFormatter.write_dl()` in `src/click/formatting.py` to control whether definition list terms wrap onto new lines when they exceed `col_max`.

### Specification and Requirements

1. **API Signature**:
   ```python
   def write_dl(
       self,
       rows: cabc.Iterable[tuple[str, str]],
       col_max: int = 30,
       col_spacing: int = 2,
       wrap_term: bool = False,
   ) -> None:
   ```

2. **Behavior (`wrap_term=False`, default / existing behavior)**:
   - When a term's visible length (`term_len(first)`) exceeds `col_max`, the term is written on its own line, followed by a newline, and the definition starts on the next line aligned with the second column (`first_col + self.current_indent`).

3. **Behavior (`wrap_term=True`, new feature)**:
   - When `wrap_term=True`, if a term exceeds `col_max` (or the available table column budget), instead of forcing the term onto its own line, the term itself is wrapped using `wrap_text()` with a width equal to `col_max` (or `first_col - col_spacing`) and indented appropriately (`'':>{self.current_indent}}`).
   - Each line of the wrapped term is followed by the second-column definition text (if present) aligned in the second column, or if the term takes multiple lines, subsequent lines of the term are formatted with the definition aligned properly. Specifically, when `wrap_term=True`, long terms are wrapped within the first column width (`col_max`), and the definition is placed either on the same line as the final line of the wrapped term (if it fits) or wrapped/indented relative to the second column.
   - More precisely, when `wrap_term=True`, wrap the `first` string using `wrap_text(first, width=col_max, initial_indent=' ' * self.current_indent, subsequent_indent=' ' * (self.current_indent + 2))` (or similar hanging indent for the term itself, or matching `col_max`), and align the description definition in the second column (`first_col + self.current_indent`). If `first` wraps into multiple lines, each line of `first` is printed with appropriate indentation, and the `second` definition description is placed on the final line of the wrapped term (if there is space) or indented below.
   - Let's define the exact standard alignment for `wrap_term=True`:
     - Wrap `first` using `wrap_text(first, width=col_max, initial_indent=" " * self.current_indent, subsequent_indent=" " * (self.current_indent + 2))` (or initial indent matching current indent and subsequent lines indented by `self.current_indent + 2` or `self.current_indent`).
     - Split wrapped `first` into lines.
     - For all lines of `first` except the last one, output the indented line of `first` followed by a newline.
     - For the last line of `first`, output it, and then if there is a `second` definition:
       - Compute padding between the last line of the wrapped term and the second column (`first_col`). If the last line of the term (including current_indent) exceeds `first_col - col_spacing`, put the description on a new line at `first_col + self.current_indent`. Otherwise, pad with spaces up to `first_col + self.current_indent` and write the first line of the `second` definition, followed by remaining lines of `second` indented at `first_col + self.current_indent`.

4. **Edge Cases**:
   - Term width exceeding available column width: handled gracefully by wrapping the term or placing it correctly without crashing.
   - Empty term or empty definition strings: empty terms/definitions produce correct blank spaces/newlines without raising index errors.
   - Combined with custom column padding and indentation levels.
