# Parameter Type Input Sanitization Hook

## Overview

This task adds a `sanitize` method hook to `ParamType` in `src/click/types.py`. The `sanitize` method runs on raw input values before conversion (`convert`), enabling automatic preprocessing such as stripping whitespace, case-folding, or removing punctuation.

## Specifications

### 1. `ParamType.sanitize` Method Signature & Default Behavior

Add the following method to `ParamType`:

```python
    def sanitize(
        self, value: _InputT_contra, param: Parameter | None, ctx: Context | None
    ) -> _InputT_contra:
        """Sanitize the raw input value before conversion.

        This is called by :meth:`__call__` prior to :meth:`convert`.
        The default implementation returns the value as-is.

        :param value: The raw input value to sanitize.
        :param param: The parameter that is using this type. May be ``None``.
        :param ctx: The current context. May be ``None``.

        .. versionadded:: 8.5.1
        """
        return value
```

### 2. Integration into `ParamType.__call__`

Update `ParamType.__call__` so that `sanitize` is invoked on the input value before `convert` is called when `value is not None`:

```python
    def __call__(
        self,
        value: _InputT_contra | None,
        param: Parameter | None = None,
        ctx: Context | None = None,
    ) -> _ValueT_co | None:
        if value is not None:
            value = self.sanitize(value, param, ctx)
            return self.convert(value, param, ctx)
        return None
```

### 3. Edge Cases & Requirements

- **Type Safety / Generics**: `sanitize` accepts `_InputT_contra` and returns `_InputT_contra` (or compatible type).
- **Subclassing**: Custom parameter types can override `sanitize` to clean up strings or other inputs (e.g., stripping whitespace or lowercasing) before `convert()` validates or parses them.
- **Backwards Compatibility**: All existing click tests and parameter behaviors must remain fully functional.

## Usage Example

```python
import click

class StrippedInt(click.ParamType):
    name = "integer"

    def sanitize(self, value, param, ctx):
        if isinstance(value, str):
            return value.strip()
        return value

    def convert(self, value, param, ctx):
        try:
            return int(value)
        except ValueError:
            self.fail(f"{value!r} is not a valid integer", param, ctx)
```
