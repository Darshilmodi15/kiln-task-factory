Implement `required_if_any` validation support for `click.Option` in `pallets/click` 8.5.1.

### Requirements & API Specification

1. **`click.Option` Constructor Parameter**:
   - Add `required_if_any: cabc.Sequence[str] | None = None` to `click.Option.__init__`.
   - Store it as `self.required_if_any = required_if_any`.
   - Do NOT add `required_if_any` to `Parameter` (arguments should not receive it or have it, preventing attribute errors on arguments).

2. **Validation Behavior & Parameter Processing Order**:
   - Click processes parameters in the order they are registered on the command. If option `--bar` (with `required_if_any=["foo"]`) is defined *before* option `--foo`, when `--bar` is processed, `--foo`'s value may not have been fully consumed and recorded in `ctx.params` yet!
   - Therefore, conditional validation for `required_if_any` should be performed during command invocation after all parameters have been parsed and processed, or check against `opts` / parameter values parsed during the command invocation cycle. Alternatively, perform the check at the end of parameter processing or inside `Command.parse_args` / `Command.invoke` / `Parameter.handle_parse_result`.
   - Robust approach: In `Option.handle_parse_result` or after all options are processed (or by checking `opts` passed to `handle_parse_result` / `ctx.params` / parser state), verify if any dependent option is present.
   - Specifically, when validating `required_if_any` for an `Option`:
     - A dependent option/parameter is considered present if it was specified by the user (source is `COMMANDLINE`, `ENVIRONMENT`, or `DEFAULT_MAP`, i.e., `source > ParameterSource.DEFAULT`), AND its value is not missing.
     - Note that if parameters are processed sequentially, to support arbitrary option definition order, we can check `opts` (the raw parsed options dictionary passed to `handle_parse_result`) or check `ctx.get_parameter_source(dep_name)` and whether `dep_name` is in `opts` or `ctx.params`.
     - When `self.value_is_missing(value)` is `True`, check each dependent name in `self.required_if_any`:
       - Find the parameter object corresponding to the dependent name (matching `p.name` or option strings).
       - Check if that dependent parameter was provided (its source in `ctx` is `> ParameterSource.DEFAULT`, or it is present in `opts` passed to `handle_parse_result`).
       - If any dependent option is provided/present, raise `MissingParameter(ctx=ctx, param=self)`.

3. **Error Handling & Exception Messages**:
   - `MissingParameter` should be raised, referencing the context and parameter. Click's existing missing parameter handling formats the appropriate error message.

4. **Edge Cases**:
   - **Dependent option present with default value vs explicitly passed**: If a dependent option only has its default value (source `DEFAULT`), it is NOT considered provided for `required_if_any` purposes.
   - **Multiple options in `required_if_any`**: If any one of them is provided, the target option becomes required.
   - **Arguments**: Must remain unaffected (no attribute errors).
