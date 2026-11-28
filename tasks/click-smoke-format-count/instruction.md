The click repository is checked out at `/app/click`.

Add a function `format_count(count, singular, plural=None)` to `click.utils` (in `src/click/utils.py`).

It must return a string made of the count, a single space, and a noun:

- If `count` is exactly `1`, use `singular`.
- Otherwise (including `0` and negative numbers), use `plural`.
- If `plural` is not given, use `singular` with an `"s"` appended.

Examples:

```python
from click.utils import format_count

format_count(1, "file")             # "1 file"
format_count(3, "file")             # "3 files"
format_count(0, "file")             # "0 files"
format_count(2, "child", "children")  # "2 children"
```

Do not change the behavior of any existing click function.
