Add custom delimiter support to `Tuple` parameter type in `src/click/types.py`.

### Requirements

1. **`Tuple` Delimiter Support**:
   - By default in Click, an option or argument using a `Tuple` with `nargs=1` (or fixed `nargs`) receives multiple tokens from the command line if `nargs > 1`, but when a tuple is used as a single parameter type where `nargs` is not explicitly set or equals the tuple arity, the parser passes separate tokens or a single string depending on how it's invoked. Specifically, when `--point 10,20` is passed, Click's parser treats `"10,20"` as a single string argument token to the option unless `nargs` matches the tuple length or custom parsing splits it.
   - To support custom delimiters cleanly and robustly for both options and arguments (where users pass a single combined string like `10,20`), when `Tuple.__init__(self, types, delimiter=None)` receives a `delimiter`, we must set `self.delimiter = delimiter`.
   - Furthermore, because Click options with a tuple type default to `nargs = len(types)` if `nargs` is not specified, when someone specifies an option like `@click.option("--point", type=click.Tuple([int, int], delimiter=","))`, Click's parser expects 2 separate command-line tokens by default unless `nargs=1` is explicitly passed or unless `Tuple` handles incoming sequences/strings appropriately. To allow users to pass either `--point 10 20` (standard multi-value) OR `--point 10,20` (single token split by delimiter), or when `nargs` is configured such that a single string or sequence of tokens is received:
     - Update `Tuple.arity`: if `delimiter` is provided, `arity` should be `1` (so the parser consumes 1 token as a string and lets `Tuple.convert` split it via `delimiter`), UNLESS `nargs` or arity handling requires otherwise. Wait, let's look at Click's `Parameter` and `Tuple`: Click options with a tuple type set `nargs = len(types)` by default. If we want `--point 10,20` (1 token) to work when `nargs` defaults to `len(types)`, Click's command parser checks `parameter.nargs`. If `nargs` is `2`, Click requires 2 separate CLI arguments (`--point 10 20`). If the user specifies `delimiter=","`, they want to pass 1 token (`--point 10,20`). Therefore, if `delimiter` is set, `Tuple.arity` should return `1` (or `self.arity` should be `1` when `delimiter` is not None, or `len(self.types)` otherwise). Let's check: if `arity` is `1` when `delimiter` is set, then the parser consumes 1 token (e.g. `"10,20"`), and `convert` receives that single string and splits it into `len(self.types)` items using `delimiter`! If `delimiter` is `None`, `arity` is `len(self.types)`.
     - Let's verify `Tuple.arity`:
       ```python
       @property
       def arity(self) -> int:
           if self.delimiter is not None:
               return 1
           return len(self.types)
       ```
     - In `Tuple.convert(self, value, param, ctx)`:
       - If `self.delimiter is not None` and `isinstance(value, str)`:
         `value = value.split(self.delimiter)`
       - Also handle cases where `value` might be passed as a sequence or single item.
   - Update `Tuple.to_info_dict()` to include `"delimiter": self.delimiter` when `self.delimiter is not None`.

2. **Backwards Compatibility & Click Conventions**:
   - Preserve existing behavior when `delimiter=None` (`arity` is `len(self.types)`).
   - Ensure all existing click tests pass without modification.
   - Do NOT add any new top-level stdlib imports to `src/click/types.py`.
