Add a new parameter type `UnitMultiplier` to `src/click/types.py` that parses byte or time strings (or other scaled numeric strings) with size/scale suffixes into raw numeric values.

### Requirements

1. **Class Definition & Public API**:
   - Add `UnitMultiplier` class inheriting from `ParamType` (or `_NumberParamTypeBase` / similar number parameter type infrastructure so it integrates naturally with Click).
   - Constructor signature:
     ```python
     def __init__(
         self,
         multipliers: t.Mapping[str, int | float],
         base_type: ParamType = INT,
     ) -> None:
     ```
   - Store `multipliers` (mapping suffix strings to numeric scale factors, e.g., `{"K": 1024, "M": 1024*1024}`) and `base_type` (defaulting to `INT`).
   - `name`: should be `"unit multiplier"` or similar descriptive string.

2. **Parsing & Conversion Behavior (`convert`)**:
   - Accept input values that are already the correct numeric type (e.g. `int` or `float`), returning them directly or via `base_type.convert(...)`.
   - Accept string inputs. A string input may:
     - Be a plain number (e.g., `"100"`, `"42.5"`), in which case it is parsed via `base_type`.
     - End with one of the keys in `multipliers` (case-sensitive or insensitive? Suffixes in `multipliers` should be checked; exact match or case-insensitive matching—support standard suffix matching where the suffix is stripped and the numeric part is converted using `base_type` and multiplied by the corresponding multiplier value).
     - *Edge cases*:
       - If an invalid or unsupported unit suffix is provided (e.g., suffix not in `multipliers`, or trailing characters that don't form a valid number+suffix), raise a clean `BadParameter` error using `self.fail(...)`.
       - Values supplied without any unit suffix parse normally through `base_type`.
       - Negative numbers combined with multipliers (e.g., `"-10K"`) must parse correctly (resulting in `-10240`).
       - If `base_type` conversion fails on the numeric portion (e.g. `"abcK"` or `"1.5K"` with `INT`), raise `BadParameter`.

3. **CRITICAL Click Rules**:
   - **NO new top-level stdlib imports** in `src/click/types.py`. Import any extra modules (like `re`, etc.) lazily *inside* methods/functions.
   - Preserve backwards compatibility so all existing click tests pass.
   - Do not touch `click.edit` or `Editor`.
