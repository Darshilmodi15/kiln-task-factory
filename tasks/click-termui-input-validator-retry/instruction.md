===INSTRUCTION
Implement `max_attempts` support on `click.prompt` in `src/click/termui.py`.

### Specifications

1. **API Signature Update**:
   Update `click.prompt` in `src/click/termui.py` to accept an optional keyword parameter `max_attempts: int | None = None`.
   Update both `@t.overload` definitions and the main function implementation signature:
   ```python
   max_attempts: int | None = None
   ```

2. **Behavior & Error Handling**:
   - **Pre-check**: If `max_attempts` is provided and `max_attempts <= 0`, raise `BadParameter(_("Maximum attempts exceeded."))` immediately before displaying any prompt.
   - **Attempt Tracking**: 
     - Track the number of failed validation attempts (`attempts = 0`).
     - A validation failure occurs when:
       1. `value_proc` (or type conversion) raises a `UsageError`.
       2. Confirmation prompt values do not match (`value == value2` is false).
     - Each time a validation failure occurs, increment `attempts` by 1 (`attempts += 1`).
     - Once `attempts >= max_attempts`, raise `BadParameter(_("Maximum attempts exceeded."))`.
   - **Successful Input**: Successful input validation and matching reset or bypass attempt limits and immediately return the resulting value `result`.
   - **Backwards Compatibility**: If `max_attempts` is `None`, `prompt` continues to prompt indefinitely until valid input is received.

### Example Usage

```python
import click

# Raises BadParameter immediately if max_attempts is <= 0
# Prompts up to 3 times on invalid input, then raises BadParameter("Maximum attempts exceeded.")
value = click.prompt("Enter value", type=int, max_attempts=3)
```

*(Note: Do not add new top-level standard library imports to `src/click/termui.py` unless necessary; use local imports if required.)*
===END===
