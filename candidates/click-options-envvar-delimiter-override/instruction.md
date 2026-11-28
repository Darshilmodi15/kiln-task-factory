Implement support for `envvar_delimiter` in `click.Option` to allow custom delimiters (such as commas or semicolons) when loading multi-value or list options from environment variables.

### Specification & Requirements
1. **API Signature**:
   - Update `click.Option.__init__` to accept `envvar_delimiter: t.Optional[str] = None`.
   - Store `self.envvar_delimiter = envvar_delimiter`.

2. **Behavior & Edge Cases**:
   - **Default Fallback**: When `envvar_delimiter is None`, environment variable splitting falls back to standard behavior (whitespace splitting via `self.type.split_envvar_value(rv)`).
   - **Custom Delimiter Splitting**: When `envvar_delimiter` is provided (e.g., `envvar_delimiter=","`) and the option is multi-valued or multiple (`multiple=True` or `nargs != 1`), the environment variable string `rv` should be split using `rv.split(self.envvar_delimiter)`.
   - **Empty Segments**: If the environment variable contains empty segments (e.g. `a,,b`), splitting or subsequent type processing handles them appropriately or as standard string splits (stripping whitespace from segments if appropriate or keeping them consistent with type behavior). Specifically, `[s.strip() for s in rv.split(self.envvar_delimiter)]` or `rv.split(self.envvar_delimiter)` should be used. Let's ensure items are split cleanly: when `envvar_delimiter` is used, split by `envvar_delimiter` and strip whitespace per segment or pass through the type conversion.
   - **Single-value Options**: If an option is a single-value option (`nargs == 1` and `not multiple`), `envvar_delimiter` is ignored or the raw string is preserved without splitting.

### Example Usage
```python
import click

@click.command()
@click.option("--items", envvar="MY_ITEMS", multiple=True, envvar_delimiter=",")
def cli(items):
    click.echo(f"Items: {items}")
```
If `MY_ITEMS="apple,banana,cherry"`, invoking `cli()` will receive `items=('apple', 'banana', 'cherry')`.
