Add a new utility function `template_cli_string` to `src/click/utils.py` that performs string templating with variable substitution. The function should support both positional and keyword arguments using Python's built-in string formatting capabilities.

## Specification

### Function Signature
```python
def template_cli_string(template: str, *args: t.Any, **kwargs: t.Any) -> str
```

### Parameters
- `template`: A string containing format placeholders using either `{}` for positional or `{name}` for named placeholders
- `*args`: Positional values to substitute into `{}` placeholders
- `**kwargs`: Named values to substitute into `{name}` placeholders

### Behavior
- Use Python's `.format()` method to perform the substitution
- Return the formatted string
- Handle mixed positional and named placeholders correctly
- Allow escaping literal braces by doubling them (`{{` and `}}`)
- Convert all values to strings using `str()` before formatting

### Edge Cases
1. Mixed positional and keyword placeholders in the same template
2. Escaping literal braces with double braces (`{{` becomes `{`, `}}` becomes `}`)
3. Handling `None` values in keyword arguments (should become `"None"` string)
4. Empty template string should return empty string
5. Template with no placeholders but with args/kwargs should return the original template

### Examples
```python
# Basic usage
template_cli_string("Hello {}", "World")  # "Hello World"
template_cli_string("Hello {name}", name="Alice")  # "Hello Alice"

# Mixed placeholders
template_cli_string("{} loves {food}", "Alice", food="pizza")  # "Alice loves pizza"

# Escaping braces
template_cli_string("{{hello}} {} {{world}}", "there")  # "{hello} there {world}"

# None values
template_cli_string("{a} and {b}", a=None, b="value")  # "None and value"
```

The function should be placed at the end of the file, after the existing utility functions and before the `__getattr__` function.
