# Task: Add `write_footer` method and section footer support to `HelpFormatter`

Provide a standardized way in `click.formatting.HelpFormatter` to write footer notes, examples, or epilogs at the bottom of help texts or sections with consistent indentation and wrapping rules, distinct from standard paragraphs.

## Requirements

1. Add the method `write_footer(self, text: str, indent_increment: int = 0) -> None` to `HelpFormatter` in `src/click/formatting.py`.
2. **Behavior and Edge Cases**:
   - Empty or whitespace-only footer text (`text.strip() == ""`) is ignored cleanly without adding empty lines or buffering anything.
   - Footer text respects the formatter width (`self.width`), the current indentation level (`self.current_indent`), plus any additional `indent_increment` passed to `write_footer`.
   - Wrapping preserves paragraphs (via `wrap_text` with `preserve_paragraphs=True`), similar to `write_text`.
   - Each line of the wrapped footer text is written with the appropriate indentation (`" " * (self.current_indent + indent_increment)`), followed by a newline (`\n`).
3. **CRITICAL Rule**:
   - Do NOT add any top-level standard library imports to `src/click/formatting.py`.
   - Preserve backwards compatibility for all existing tests.

## Usage Example

```python
import click

formatter = click.HelpFormatter(width=60)
formatter.write_footer("This is an example footer note.\n\nIt wraps nicely.")
print(formatter.getvalue())
```
