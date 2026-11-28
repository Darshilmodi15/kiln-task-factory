Implement a custom completion item sorting hook in `ShellComplete` within `src/click/shell_completion.py` for Click 8.5.1.

### Requirements

1. **Add `sort_completions` method to `ShellComplete`**:
   - Signature: `def sort_completions(self, completions: t.List[CompletionItem[t.Any]], incomplete: str) -> t.List[CompletionItem[t.Any]]:`
   - Default behavior: Returns the `completions` list as-is without modifying its order.
   - Purpose: Allows subclasses or custom user instances of `ShellComplete` to override how completion items are sorted or prioritized based on the `incomplete` prefix/string or item metadata.

2. **Integration into `ShellComplete.complete`**:
   - Update `complete(self) -> str` to call `self.sort_completions(completions, incomplete)` right after obtaining completions via `self.get_completions(args, incomplete)`, and before formatting them.

3. **Edge Cases & Error Handling**:
   - **Empty lists**: Must handle empty completion lists gracefully by returning an empty list.
   - **Identical scores/names**: Maintain relative ordering stability when sorting keys/scores are equal.
   - **Custom sorting functions raising exceptions**: If a custom implementation of `sort_completions` or a sorting key raises an unexpected exception during completion formatting, standard exception propagation is expected.

### Usage Example

```python
import typing as t
from click.shell_completion import ShellComplete, CompletionItem

class CustomSorterComplete(ShellComplete):
    name = "custom"
    source_template = ""
    
    def sort_completions(self, completions: t.List[CompletionItem[t.Any]], incomplete: str) -> t.List[CompletionItem[t.Any]]:
        # Prioritize items starting with `incomplete`, then sort alphabetically
        return sorted(
            completions,
            key=lambda item: (not str(item.value).startswith(incomplete), str(item.value))
        )
```
