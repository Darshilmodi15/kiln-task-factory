Create a new decorator `metadata` in `src/click/decorators.py` that allows adding rich metadata to Click commands. The decorator should:

1. Accept arbitrary keyword arguments as metadata key-value pairs
2. Store metadata to be applied when the command is created
3. Support merging metadata when applied multiple times (later values override earlier ones)
4. Work with both `@command` and `@group` decorators
5. Allow metadata inheritance in grouped commands where child commands inherit parent metadata
6. Show deprecation warnings when a deprecated command is invoked

The decorator signature should be:
```python
def metadata(**kwargs: t.Any) -> t.Callable[[FC], FC]: ...
```

Key behaviors:
- Metadata should be stored and applied when the command is created
- When applied multiple times, merge dictionaries with later values taking precedence
- For deprecated commands (where `deprecated=True` in metadata), show a warning when the command is invoked
- In grouped commands, child commands should inherit parent metadata, but their own metadata takes precedence in case of conflicts
- The deprecation warning message should be: "DeprecationWarning: The command '<command_name>' is deprecated and will be removed in a future version."

Error handling:
- Raise `ValueError` if metadata keys conflict with reserved names like `__metadata__`

Example usage:
```python
@click.command()
@click.metadata(category="admin", version="1.2.0", deprecated=False)
def user_add():
    pass

@click.group()
@click.metadata(category="database", owner="db-team")
def db():
    pass

@db.command()
@click.metadata(version="2.1.0", deprecated=True)  # Inherits category="database", owner="db-team"
def backup():
    pass
```
