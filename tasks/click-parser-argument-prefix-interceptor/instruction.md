Implement a feature in `src/click/parser.py` that enables `OptionParser` to recognize custom option/argument prefix sequences (such as `+`, `/`, or multi-character custom prefixes), giving CLI authors flexibility for non-POSIX command-line syntaxes.

### Detailed Requirements

1. **API Signature and Parameter**:
   - Update `_OptionParser.__init__` to accept an optional `prefix_chars: str = "-"` parameter:
     ```python
     def __init__(self, ctx: Context | None = None, prefix_chars: str = "-") -> None:
     ```
   - Store `self.prefix_chars = prefix_chars`.
   - Initialize `self._opt_prefixes` based on `prefix_chars`: each character in `prefix_chars` and any doubled forms if applicable (e.g. if `prefix_chars` contains `-`, include `--`).

2. **Parsing Integration and Edge Cases**:
   - Ensure `_process_args_for_options` checks against `self._opt_prefixes`.
   - In `_match_long_opt` and `_match_short_opt`, ensure options registered with custom prefixes (such as `+foo` or `/bar`) are correctly matched and processed without raising `NoSuchOption` or treating them as invalid short option sequences.
   - When `prefix_chars=""`, `self._opt_prefixes` should be empty.
   - Maintain backward compatibility so all existing click tests pass successfully.

### Usage Example
```python
from click.parser import _OptionParser
parser = _OptionParser(prefix_chars="+/")
```
