Implement the `secure_choice` function in `src/click/termui.py` to prompt users to select from a masked/hidden choice set.

### Specifications
- **Function Signature:**
  ```python
  def secure_choice(
      text: str,
      choices: cabc.Sequence[str],
      default: str | None = None,
      show_choices: bool = True,
  ) -> str:
  ```
- **Behavior:**
  - Validates that `choices` is not empty. If `choices` is empty, raise a `ValueError`.
  - Prompts the user using `prompt(...)` with `hide_input=True`, passing a `Choice(choices)` type and `show_choices=show_choices`.
  - Handles interactive EOF or KeyboardInterrupt errors properly (raising `Abort`).
  - Ensures invalid choices re-prompt or raise a `UsageError` consistent with `click.prompt`.
- **CRITICAL:** Do NOT add any new top-level stdlib imports to `src/click/termui.py`.

### Examples
```python
import click

# Prompts securely and validates choice against ("admin", "user", "guest")
role = click.secure_choice("Select role", ["admin", "user", "guest"])
```
