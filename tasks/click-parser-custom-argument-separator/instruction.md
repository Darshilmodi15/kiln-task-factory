Add support for custom separators in argument parsing by implementing a new function `split_by_separator` in `src/click/parser.py`. This function should:

1. Be defined in `src/click/parser.py` with signature:
   ```python
   def split_by_separator(args: str, separator: str = ' ') -> list[str]
   ```
2. Handle splitting strings by the given separator while respecting quoted substrings (both single and double quotes)
3. Properly handle escape sequences within quotes
4. Return a list of strings with leading/trailing whitespace stripped from each element
5. Handle edge cases:
   - Empty string input returns empty list when separator is space, or list with one element for other separators
   - Multiple consecutive separators are handled correctly (for space, multiple spaces act as single separator; for other separators, they produce empty strings)
   - Separators inside quoted strings are ignored
   - Escaped quotes within quoted strings are preserved
   - Mixed quote types are supported

Example usage:
```python
# Basic usage
split_by_separator("a,b,c", ",")  # ["a", "b", "c"]

# With whitespace
split_by_separator("a, b, c", ",")  # ["a", "b", "c"]

# With quotes
split_by_separator('a,"b,c",d', ",")  # ["a", "b,c", "d"]

# With escaped quotes
split_by_separator('a,"b\\"c",d', ",")  # ['a', 'b"c', 'd']

# Empty input
split_by_separator("", ",")  # [""]

# Consecutive separators
split_by_separator("a,,b", ",")  # ["a", "", "b"]

# Multiple spaces (special case for space separator)
split_by_separator("a  b  c")  # ["a", "b", "c"]
```

The implementation should follow Click's coding standards and not introduce any new top-level imports.
