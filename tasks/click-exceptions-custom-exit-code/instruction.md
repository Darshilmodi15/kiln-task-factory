Add support for custom exit codes to the `ClickException` class. Modify the `ClickException.__init__` method to accept an optional `exit_code` parameter that overrides the class's default exit code. Validate that the exit code is an integer between 0 and 255, raising a `ValueError` with message "Exit code must be an integer between 0 and 255" for invalid values. The `exit_code` attribute should remain a class variable that sets the default, but individual instances can override it through the constructor. All existing subclasses should continue working without changes, inheriting the new capability. Example usage:

```python
@click.command()
def cli():
    raise click.ClickException("Custom error", exit_code=10)

if __name__ == "__main__":
    cli()
# Should exit with code 10 instead of default 1
```
