Add `case_insensitive` matching support to `click.shell_completion.ShellComplete` and related completion resolution logic so that shell completion queries can match completion items case-insensitively when enabled.

### API Specifications

1. **`ShellComplete` Initialization**:
   - Update `ShellComplete.__init__` to accept an optional boolean parameter `case_insensitive: bool = False`.
   - Store it as `self.case_insensitive: bool = case_insensitive`.

2. **Case-Insensitive Matching Behavior**:
   - When `case_insensitive` is `True`, completion filtering should match items case-insensitively against the `incomplete` prefix.
   - Matching items must preserve their original casing in the suggested `CompletionItem` values returned to the shell (Note: Click's default group/command shell completion lowercases command names in `Command.shell_complete`, so to support preserving original case or matching properly when `case_insensitive=True`, ensure command/choice/custom completion items are filtered case-insensitively without lowercasing the suggestion values or appropriately handling them).
   - Exact case matches should be prioritized or appear before case-insensitive-only matches when multiple matches occur.

### Code Edits

Apply edits to `src/click/shell_completion.py`. Ensure no new top-level standard library imports are added.
