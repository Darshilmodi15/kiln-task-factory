Implement support for custom secondary flag prefix characters in Click's option parser (`src/click/parser.py`).

### Specification

1. **`_OptionParser.__init__` Signature and Parameter**:
   - Update `_OptionParser.__init__` to accept an optional `secondary_prefix: str | None = None` parameter:
     ```python
     def __init__(
         self,
         ctx: Context | None = None,
         secondary_prefix: str | None = None,
     ) -> None:
     ```
   - Store `self.secondary_prefix = secondary_prefix`.
   - If `secondary_prefix` is provided (i.e. not `None`), any option registered via `add_option` whose option string starts with `secondary_prefix` should be correctly recognized, normalized, and mapped, and its prefix(es) added to `self._opt_prefixes`.
   - Specifically, `_split_opt` or option parsing logic should account for options starting with `secondary_prefix` (e.g., `/` or `+` or similar legacy prefixes).

2. **Edge Cases & Behavior**:
   - **Conflicting primary and secondary flag prefixes**: If `secondary_prefix` conflicts with primary prefix characters or is invalid, handle robustly without breaking standard `-` and `--` prefixes.
   - **Short vs Long flags with alternative prefixes**: Ensure both short-style (single character after prefix, e.g. `/v`) and long-style (multiple characters or word after prefix, e.g. `/version`) options work seamlessly.
   - **Value attachment using `=`**: Ensure `--opt=val` and alternative prefix options with `=` (e.g. `/opt=val` or `+opt=val`) correctly parse the explicit value.

### Usage Example

```python
from click.parser import _OptionParser

parser = _OptionParser(secondary_prefix="/")
# options starting with '/' can now be added and parsed
```
