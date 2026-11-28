Add a custom matching strategy parameter (`match_type: str = 'prefix'`) to `ShellComplete` in `src/click/shell_completion.py`.

### Requirements

1. **API Signature & Parameter**:
   - Update `ShellComplete.__init__` to accept `match_type: str = 'prefix'` as a keyword parameter with default `'prefix'`.
   - Store `match_type` on the instance as `self.match_type`.
   - Valid values for `match_type` are `'prefix'`, `'substring'`, and `'exact'`. If any other value is passed, raise a `ValueError` with a descriptive error message.

2. **Matching Strategy & Filtering**:
   - When `self.match_type == 'prefix'`, preserve the existing behavior (`obj.shell_complete(ctx, incomplete)`).
   - When `self.match_type` is `'substring'` or `'exact'`, retrieve all candidate items by calling `obj.shell_complete(ctx, "")`, and then filter them based on `incomplete`:
     - `'substring'`: keep items where `incomplete in item.value` (or if `incomplete` is empty, keep all).
     - `'exact'`: keep items where `item.value == incomplete`.
   - This ensures full backwards compatibility with all existing click completion tests (like `test_command`, `test_group`, path completion, choice completion prefixes, etc.) while providing custom filtering strategies when requested.
