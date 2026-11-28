Implement the `value_transform` feature for `click.Option` (and `@click.option`) in `pallets/click` 8.5.1.

### Specifications
1. **API & Parameters**:
   - Add `value_transform: t.Optional[t.Callable[[t.Any], t.Any]] = None` parameter to `click.Option.__init__`.
   - Support `value_transform` in `@click.option(..., value_transform=None)`.
   - Store `self.value_transform` on the `Option` instance.

2. **Behavior & Execution**:
   - The transformation function specified by `value_transform` must be applied to the option's parsed and type-converted value *before* it is passed to any parameter callback or stored in `ctx.params` / passed to the command callback.
   - **Timing**: It runs after type casting (`type_cast_value`) and before `callback` execution in `process_value`.
   - **Edge Cases**:
     - **Multiple values or `nargs > 1`**: If `multiple=True` or `nargs != 1`, apply `value_transform` element-wise to each item in the resulting tuple/sequence (if `value` is not empty or `UNSET`). Specifically:
       - If `self.multiple`: `tuple(self.value_transform(x) for x in value)`
       - If `self.nargs != 1`: `tuple(self.value_transform(x) for x in value)`
       - Otherwise (`nargs == 1` and not multiple): `self.value_transform(value)`
     - **Default values**: Default values (whether derived from `default`, `default_map`, or environment variables) also pass through `value_transform` when processed via `process_value`.
     - **Exceptions**: If `value_transform` raises an exception (e.g., `ValueError`, `TypeError`), catch it and raise a `BadParameter` exception containing the error message, associated with the context and parameter.

3. **Usage Example**:
   ```python
   @click.option("--name", value_transform=lambda s: s.strip().lower())
   def cli(name):
       click.echo(f"Hello {name}")
   ```
