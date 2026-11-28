Implement the `format_default` parameter on `click.prompt()` in `src/click/termui.py` to allow developers to customize how default values are rendered inside prompt bracket strings (e.g., `[default_value]`).

### Requirements:
1. Add `format_default: t.Optional[t.Callable[[t.Any], t.Any]] = None` to `click.prompt()` signature and overloads.
2. Update internal prompt building (`_build_prompt` in `src/click/termui.py`) so that if `format_default` is provided and `default` is not `None`:
   - It is called with `default`.
   - The returned formatted value is wrapped in brackets in the prompt preview.
3. Edge Cases:
   - If `format_default` returns non-string types or complex objects, handle them correctly.
   - If `show_default=False` and `format_default` is supplied, `show_default=False` takes precedence and the default preview is hidden.
   - If `default` is `None`, `format_default` is not invoked.
4. Code Hygiene:
   - Do NOT add any top-level stdlib imports to `src/click/termui.py`.
   - Preserve backwards compatibility with all existing Click tests.
