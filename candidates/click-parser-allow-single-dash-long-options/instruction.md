Implement single-dash long option support in `click.parser.OptionParser`.

### Requirements

1. **API & Configuration**:
   - Add parameter `allow_single_dash_long: bool = False` to `click.parser.OptionParser.__init__`.
   - Store it as `self.allow_single_dash_long: bool`.

2. **Parser Behavior**:
   - When `allow_single_dash_long=True`, single-dash long options (e.g. `-option`, `-foo=bar`) should be recognized and matched as long options.
   - Specifically, when processing an option starting with a single dash (length > 2, or containing `=`), if `allow_single_dash_long` is `True`, the parser attempts to match it as a long option first. If it is not a registered long option (and not a short option), it raises `NoSuchOption` (or handles unknown options according to `ignore_unknown_options`) without falling back to short option clustering.
   - If `allow_single_dash_long` is `False` (default), single-dash options of length > 2 fall back to short option clustering/parsing (`_match_short_opt`) as in standard Click behavior.

3. **Edge Cases**:
   - **Short option clustering collision**: When `allow_single_dash_long=True`, a 3-character single dash argument like `-abc` is checked. If it is not a known short option and `len(arg) > 2`, it is treated as a single-dash long option. If `len(arg) == 2` (e.g., `-a`), it is always treated as a short option regardless of `allow_single_dash_long`.
   - **Values with equals sign**: Single-dash long options supporting `=value` syntax (e.g., `-option=value`) must correctly parse and assign the explicit value.
   - **Help flags and standard boolean flags**: Flags like `-help` or `-version` invoked with a single dash work correctly when `allow_single_dash_long=True`.

### Examples

```python
import warnings
with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    from click.parser import OptionParser

parser = OptionParser(allow_single_dash_long=True)
```
