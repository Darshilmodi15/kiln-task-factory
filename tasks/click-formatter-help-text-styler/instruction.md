## Target Module File Path
- `src/click/formatting.py`

## Overview
Extend `HelpFormatter` to support applying custom text styling (such as colors or bold formatting) to help text sections while preserving existing indentation and multi-line structures. Adhere to the Click lazy-import constraint by not adding new top-level standard library imports.

## Public API

### Modified Class: `HelpFormatter`

#### Updated Constructor Signature
```python
def __init__(
    self,
    indent_increment: int = 2,
    width: int | None = None,
    max_width: int | None = None,
    styles: dict[str, typing.Callable[[str], str]] | None = None,
) -> None:
```

Parameters:
- `indent_increment`: Number of spaces to indent per indentation level.
- `width`: Maximum width of formatted lines (optional).
- `max_width`: Maximum width threshold (optional).
- `styles`: Optional dictionary mapping style names to callables. Each styling callable accepts a string and returns a styled string. If `None` or empty, no styling is applied.

#### New Method Signature
```python
def write_styled_text(self, text: str, style: str) -> None:
```

Parameters:
- `text`: The string to style and write into the formatter buffer.
- `style`: The key corresponding to a styling function in the formatter's styling dictionary.

## Behavioral Specification
1. If `text` is empty (`""`), return immediately without writing anything to the buffer.
2. If the specified style exists within the configured styles dictionary, apply the corresponding styling callable to each line of the input text individually before writing.
3. If the specified style is absent from the styles dictionary or if no styles dictionary was provided, use the text unstyled.
4. Apply the formatter's current indentation level to each written line, matching the behavior of standard text writing while correctly handling multi-line strings, trailing newlines, and preserving line breaks.
