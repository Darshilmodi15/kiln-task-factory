# Add Automatic Retry Suggestions to Exceptions

## Overview
Extend `ClickException` to optionally include retry suggestions that guide users on how to fix common errors, improving CLI usability.

## Public API Changes
Modify `src/click/exceptions.py`:

### Class: `ClickException`
Update constructor signature:
```python
def __init__(self, message: str, suggestion: str | None = None) -> None
```

Add readonly property:
```python
@property
def suggestion(self) -> str | None: ...
```

## Behavior Specification
1. When `suggestion` is provided and not empty, append it to the error message in the format:
   ```
   Error: <message>

   Suggestion: <suggestion>
   ```
2. When `suggestion` is `None` or empty string, show only the original error message
3. The suggestion should be displayed after the main error message but before any usage help
4. Preserve all existing formatting and coloring behavior
5. Work correctly in both terminal and non-terminal environments

## Edge Cases
1. If `suggestion` is `None` or empty string, behave exactly as before
2. If `message` contains formatting placeholders, they should not interfere with suggestion display
3. In non-terminal environments, suggestions should still be displayed consistently
4. All subclasses of `ClickException` should inherit this behavior automatically

## Examples
```python
# With suggestion
raise ClickException("File not found", "Check that the file exists and try again")

# Without suggestion (existing behavior)
raise ClickException("File not found")
```

Should produce respectively:
```
Error: File not found

Suggestion: Check that the file exists and try again
```

and
```
Error: File not found
```
