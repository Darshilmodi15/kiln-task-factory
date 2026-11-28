Implement category group headers for shell completion items in `src/click/shell_completion.py`.

### Requirements

1. **`CompletionItem` Updates**:
   - Add an optional `group: str | None = None` parameter to `CompletionItem.__init__`.
   - Update `__slots__` and instance attributes so `group` is stored and accessible as `item.group`.
   - Update the docstring to document `group`.

2. **Shell-Specific Formatting and Graceful Degradation**:
   - Support group headers in `CompletionItem` formatting across shells (`ZshComplete`, `FishComplete`, `PowerShell` / `PowerShellComplete`, and `BashComplete`).
   - For **Zsh (`ZshComplete.format_completion`)**: When `group` is provided, include it in the formatted output so it outputs 4 lines: `type`, `value`, `help`, `group` (defaulting `help` to `_` if not provided, and `group` to `_` if not provided).
   - For **Fish (`FishComplete.format_completion`)**: When `group` is provided, incorporate the group header into the item's description/help string (e.g. `[Group] help` or `[Group]`) when formatting.
   - For **PowerShell (`PowerShellComplete.format_completion`)**: When `group` is provided, include it in the formatted output (returning 4 lines: `type`, `value`, `help`, `group`).
   - For **Bash (`BashComplete.format_completion`)**: Gracefully ignore `group` and output standard completion formatting (`type,value`).

3. **Concrete Usage Example**:
   ```python
   from click.shell_completion import CompletionItem

   item = CompletionItem("db-backup", help="Run database backup", group="Database Commands")
   assert item.group == "Database Commands"
   ```
