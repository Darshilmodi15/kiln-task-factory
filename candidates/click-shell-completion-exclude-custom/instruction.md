Implement support for a custom completion filter callback (`completion_filter`) on `click.shell_completion.ShellComplete` (and its subclasses, such as `BashComplete`, `ZshComplete`, `FishComplete`, and `PowerShellComplete`) in `src/click/shell_completion.py`.

### Requirements

1. **API Signature & Parameter**:
   - Add `completion_filter: cabc.Callable[[CompletionItem[t.Any]], bool] | None = None` as an optional keyword-only argument to `ShellComplete.__init__` (or positional/keyword with default `None`, ensuring backwards compatibility).
   - Store it as an instance attribute `self.completion_filter`.

2. **Filtering Behavior**:
   - In `ShellComplete.get_completions(self, args: list[str], incomplete: str) -> list[CompletionItem[str]]`, after retrieving completion items from the resolved object (`obj.shell_complete(ctx, incomplete)`), filter the resulting list using `self.completion_filter` if it is not `None`.
   - Only include items for which `self.completion_filter(item)` evaluates to truthy.
   - If `completion_filter` is `None`, do not filter the completion items.

3. **Edge Cases**:
   - Filter callable raising exceptions or returning non-boolean types (handled via standard Python boolean truthiness).
   - Empty completion item lists after filtering.
   - Filtering applied across different shell backends (Bash, Zsh, Fish, PowerShell).

### Usage Example

```python
import click
from click.shell_completion import ShellComplete, CompletionItem

def my_filter(item: CompletionItem) -> bool:
    # Exclude any completion values starting with secret_
    return not item.value.startswith("secret_")

completer = ShellComplete(cli, {}, "mycli", "_MYCLI_COMPLETE", completion_filter=my_filter)
```
