Implement support for custom assignment characters for long options in `click.parser.OptionParser` (`src/click/parser.py`).

### Detailed Requirements

1. **API Signature & Initialization**:
   - Update `_OptionParser.__init__(self, ctx: Context | None = None, assign_chars: str = "=")` to accept an optional `assign_chars` string parameter (defaulting to `"="`).
   - Store `self.assign_chars: str = assign_chars` on the parser instance.

2. **Assignment Character Parsing (`_process_opts`)**:
   - In `_OptionParser._process_opts(self, arg: str, state: _ParsingState)`:
     - Instead of checking only for `"="` (`if "=" in arg:`), check if any character present in `self.assign_chars` is present in `arg`.
     - When splitting long options with an assignment character, find the *first* occurrence among `self.assign_chars` present in `arg`, and split `arg` at that index into `long_opt` and `explicit_value`.
     - For example, if `assign_chars="=:"`, then both `--opt=value` and `--opt:value` must be successfully split into `long_opt` and `explicit_value`.
     - If multiple characters from `assign_chars` are present in `arg` (e.g., `--opt:foo=bar`), splitting at the first encountered assignment character (`:` -> `long_opt = "--opt"`, `explicit_value = "foo=bar"`) is expected.

3. **Edge Cases**:
   - **Multiple assign characters**: Configured simultaneously (e.g., `assign_chars="=:;"`).
   - **Assignment character inside the option value**: Only split at the first assignment character; subsequent assignment characters remain part of the `explicit_value`.
   - **Short options bundled values**: Ensure short option assignment or bundled values (like `-o=val` or short options taking values) continue to work correctly and are not broken by custom long option assignment characters.
   - **CRITICAL**: Do NOT add any new top-level stdlib imports to `src/click/parser.py` (satisfying `test_light_imports`).

### Concrete Usage Example

```python
from click.parser import _OptionParser

parser = _OptionParser(assign_chars="=:")
# Can parse both --foo=bar and --foo:bar
```
