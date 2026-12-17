Add configurable maximum width control for help text wrapping in Click's HelpFormatter. This allows CLI authors to create more readable help texts that adapt to different terminal sizes or follow specific style guides.

Modify the `HelpFormatter` class in `src/click/formatting.py`:

1. Update the constructor signature to `__init__(self, indent_increment=2, width=None, max_width=80)`
2. When `width` is `None`, auto-detect terminal width but clamp it to `max_width` and ensure it's at least 50
3. Add validation to ensure `max_width` is not less than `indent_increment`
4. When `width` is explicitly provided, use it as-is (even if it's small or negative)
5. Update docstring to document the new `max_width` parameter

The feature should work as follows:
- If `width` is explicitly provided, use it directly regardless of `max_width` (preserving backward compatibility)
- If `width` is `None`, detect terminal width and clamp it to `max_width`, but ensure it's at least 50
- If `max_width` is less than `indent_increment`, raise `ValueError` with message "max_width cannot be less than indent_increment"

Example usage:
```python
# Default behavior (max_width=80)
formatter = HelpFormatter()

# Custom max width
formatter = HelpFormatter(max_width=120)

# Explicit width ignores max_width
formatter = HelpFormatter(width=50, max_width=120)  # width will be 50

# Invalid max_width
formatter = HelpFormatter(max_width=1)  # Raises ValueError
```
