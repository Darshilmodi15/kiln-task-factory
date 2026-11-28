Implement `max_completions` support in Click's shell completion system (`src/click/shell_completion.py`) to limit completion item counts and optionally append a truncation indicator item when completions exceed the limit.

### Requirements

1. **API Signature / Parameter Addition**:
   - Update `ShellComplete.get_completions(self, args: list[str], incomplete: str, max_completions: int | None = None) -> list[CompletionItem[str]]`.
   - Update `ShellComplete.complete(self, max_completions: int | None = None) -> str`.

2. **Truncation Behavior (`max_completions`)**:
   - If `max_completions` is provided and is a positive integer (`> 0`), limit the returned list of completion items to at most `max_completions`.
   - If the total number of completion items exceeds `max_completions`, truncate the list and append a special truncation completion item to the end of the returned list:
     - Value: `"..."`
     - Type: `"plain"`
     - Help: `"Results have been truncated..."`
     - Specifically, if `max_completions` is `N`, and there are more than `N` items, return `N - 1` regular completion items followed by 1 truncation completion item (`CompletionItem("...", type="plain", help="Results have been truncated...")`), resulting in exactly `max_completions` total items.
     - If `max_completions` is less than or equal to `0` or `None`, do not apply any item limit or truncation.
     - If the number of completion items is less than or equal to `max_completions`, return all items without adding a truncation item.

3. **Constraints & Rules**:
   - Preserve 100% backwards compatibility with existing behavior when `max_completions` is `None`.
   - Do NOT add new top-level stdlib imports to `src/click/shell_completion.py`.
   - Do not touch `click.edit` or `Editor`.

### Usage Example

```python
from click.shell_completion import BashComplete

comp = BashComplete(cli, {}, "prog", "_PROG_COMPLETE")
completions = comp.get_completions(["sub", ""], "", max_completions=5)
```
