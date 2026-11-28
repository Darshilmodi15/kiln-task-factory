Implement support for a custom option prefix-value separator in `click.parser.OptionParser` (and `_OptionParser`) in `src/click/parser.py`.

### Detailed Specification

1. **API Signature & Initialization**:
   - Update `_OptionParser.__init__` to accept an optional `value_separator: t.Optional[str] = None` parameter (defaulting to `None`).
   - If `value_separator` is provided (e.g., `=`, `:`, or any custom string), options can be specified with that separator attached to the option name (e.g., `--option=value` or `--option:value`).
   - If `value_separator` is `None`, defaults to `=` (preserving existing backwards-compatible behavior).
   - If `value_separator` is an empty string `""`, it must be treated as `None` or disabled (i.e. no separator splitting on equal/custom characters unless attached to short options).

2. **Parser Behavior (`_process_opts`)**:
   - When inspecting an argument in `_process_opts`, check if `self.value_separator` is present in `arg`.
   - Specifically, if `self.value_separator` is set and non-empty, split on the *first* occurrence of `self.value_separator` (e.g. `arg.split(self.value_separator, 1)`).
   - *Edge Case - Multiple consecutive separators*: If `arg` contains multiple consecutive occurrences (e.g., `--option==value` with separator `=`), `arg.split("=", 1)` correctly splits into `"--option"` and `"=value"`, ensuring the value retains subsequent equal signs.
   - *Edge Case - Short options with attached values*: Short options (e.g., `-fvalue`) continue to work correctly and are not broken by custom long option value separators.
   - *Edge Case - Flags that do not accept values*: If a flag or option that does not take a value is followed by a separator (e.g., `--flag=value` where `--flag` takes no value), `_match_long_opt` raises `BadOptionUsage`.

3. **Concrete Usage Example**:
   ```python
   from click.parser import OptionParser
   from click.core import Option

   parser = OptionParser(value_separator=":")
   # ... add options ...
   opts, args, order = parser.parse_args(["--foo:bar"])
   ```
