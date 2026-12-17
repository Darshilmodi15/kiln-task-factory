# Add Help Text Styling Support to HelpFormatter

## Overview
Extend the `HelpFormatter` class to support applying consistent styling (such as colors, bold text, etc.) to help text sections. This allows CLI authors to enhance visual hierarchy and branding in CLI help output without manually injecting ANSI codes.

## Public API Changes

### Modified Class
**File**: `src/click/formatting.py`

#### Updated Constructor
```python
class HelpFormatter:
    def __init__(
        self,
        indent_increment: int = 2,
        width: int | None = None,
        max_width: int | None = None,
        styles: dict[str, typing.Callable[[str], str]] | None = None,
    ) -> None:
```

New parameter:
- `styles`: Optional dictionary mapping style names to styling functions. Each function takes a string and returns a styled string. If `None` or empty, no styling is applied.

#### New Method
```python
def write_styled_text(self, text: str, style: str) -> None:
```

Parameters:
- `text`: The text to style and write
- `style`: Name of the style to apply from the styles dictionary

Behavior:
1. If `styles` was not provided or is empty, write the text as-is
2. If the requested `style` name doesn't exist in the styles dictionary, write the text as-is
3. Otherwise, apply the styling function and write the result
4. Handle multi-line text properly by applying styling to each line separately
5. Preserve existing indentation when writing styled text

## Edge Cases
1. When `styles` dict is `None` or empty, fall back to plain text output
2. When an unknown `style` name is requested, don't crash and use plain text
3. When text contains multiple lines, apply styling to each line individually
4. When text is empty, write nothing
5. Preserve existing formatter indentation for styled text

## Usage Examples

```python
# Define styling functions (these would typically use click.style)
def red(text): 
    return f"\033[31m{text}\033[0m"

def bold(text): 
    return f"\033[1m{text}\033[0m"

# Create formatter with styles
formatter = HelpFormatter(styles={"error": red, "heading": bold})

# Use styled text writing
formatter.write_styled_text("This is an error message", "error")
formatter.write_styled_text("This is a heading", "heading")

# Unknown styles fall back to plain text
formatter.write_styled_text("Plain text", "unknown_style")
```
