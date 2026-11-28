Add custom delimiter support to the `Tuple` parameter type in `src/click/types.py`.

### Requirements

1. **`Tuple` Delimiter Support**:
   - Update `Tuple.__init__(self, types, delimiter=None)` to accept an optional `delimiter: str | None = None` parameter and store it as `self.delimiter`.
   - Update the `Tuple.arity` property:
     - If `self.delimiter is not None`, `arity` returns `1` so the parser consumes a single combined string token.
     - If `self.delimiter is None`, `arity` returns `len(self.types)` to preserve default multi-value behavior.
   - Update `Tuple.convert(self, value, param, ctx)`:
     - If `isinstance(value, str)` and `self.delimiter is not None`, split the value using `value.split(self.delimiter)` before performing the standard tuple item conversion and length checks.
   - Update `Tuple.to_info_dict()`:
     - Include `"delimiter": self.delimiter` in the returned dictionary only when `self.delimiter is not None`.

2. **Constraints & Conventions**:
   - Preserve complete backwards compatibility when `delimiter=None`.
   - Do NOT add any new top-level standard library imports to `src/click/types.py`. Import any additional modules lazily inside methods if needed.
