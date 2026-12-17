Implement a recovery suggestion formatter and hint attribute on `ClickException` and its subclasses in `src/click/exceptions.py`.

### Requirements & Public API

1. **`ClickException.__init__` Signature and Attribute**:
   - Update `ClickException.__init__(self, message: str, hint: str | None = None) -> None`.
   - Store `hint` as a public instance attribute `self.hint: str | None = hint`.

2. **`ClickException.format_hint` Method**:
   - Add a method `format_hint(self) -> str | None` to `ClickException`.
   - If `self.hint` is `None` or an empty string `""`, return `None`.
   - Otherwise, return `self.hint`.

3. **Subclasses & Parameter Forwarding**:
   - Update `UsageError.__init__`, `BadParameter.__init__`, `MissingParameter.__init__`, `NoSuchOption.__init__`, `NoSuchCommand.__init__`, `BadOptionUsage.__init__`, and `BadArgumentUsage.__init__` to accept an optional `hint: str | None = None` parameter and pass it to `super().__init__(..., hint=hint)`.

4. **Output Rendering in `show`**:
   - Update `ClickException.show(self, file: t.IO[t.Any] | None = None) -> None` so that when a hint is present (i.e. `self.format_hint()` is not `None`), it is printed right after the error message.
   - For `UsageError.show`, also render any custom hint provided via `self.format_hint()` after the error message using `_("Hint: {hint}").format(hint=hint)`.
   - The formatted hint output should be prefixed with `_("Hint: {hint}")` (translated via gettext as `_("Hint: {hint}")`) and echoed to the same `file` with the same color setting.

### Examples

```python
import click

# Raising ClickException with a recovery hint
exc = click.ClickException("Invalid configuration format.", hint="Run 'app init' to generate a default configuration.")
# exc.hint -> "Run 'app init' to generate a default configuration."
# exc.format_hint() -> "Run 'app init' to generate a default configuration."
```
