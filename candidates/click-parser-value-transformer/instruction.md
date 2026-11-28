Implement value transformation callback support during command line parsing in `click/parser.py`.

### Detailed Requirements

1. **API Changes in `src/click/parser.py`**:
   - Update `_Option.__init__` to accept an optional `transform: t.Callable[[str], t.Any] | None = None` parameter. Store it as `self.transform = transform`.
   - Update `_OptionParser.add_option` to accept `transform: t.Callable[[str], t.Any] | None = None` and forward it to `_Option(...)`.
   - In `_Option.process(self, value, state)`, apply `self.transform` to raw string values before storing them in `state.opts`.
     - Note that `_Option` instance has `self._short_opts` and `self._long_opts` populated, but not `self._long_opt` dict directly as an attribute (it has `self._short_opts` and `self._long_opts` lists).
     - If `self.transform` is provided and value is a string (and not `UNSET` or `FLAG_NEEDS_VALUE`), transform it: `value = self.transform(value)`.
     - If `nargs > 1` and `value` is a sequence, transform each element: `value = tuple(self.transform(v) if isinstance(v, str) else v for v in value)`.
     - If `transform` raises `ValueError`, catch it and raise `BadOptionUsage` using an appropriate option name.

2. **Concrete Usage Example**:
   ```python
   from click.parser import _OptionParser
   parser = _OptionParser()
   parser.add_option(None, ["--val"], dest="val", transform=int)
   ```
