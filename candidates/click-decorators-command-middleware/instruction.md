Add middleware support to the `@click.command()` decorator. This allows users to wrap commands with middleware functions that execute before the main command callback.

The feature adds a new `middleware` parameter to the `command()` decorator:

```python
def command(
    name: Optional[str] = None,
    cls: Optional[Type[Command]] = None,
    middleware: Optional[List[Callable]] = None,
    **attrs: Any
) -> Union[Command, Callable]
```

Where:
- `middleware`: An optional list of callable middleware functions. Each middleware receives the command context, command callback, and arguments, and should either call `ctx.invoke(cmd, *args, **kwargs)` to continue the chain or handle the invocation itself.
- Middleware functions are executed in order before the command callback
- Each middleware must accept `(ctx, cmd, *args, **kwargs)` and return the result of invoking the next function in the chain
- If middleware doesn't call `ctx.invoke()`, the chain stops and the middleware's return value becomes the command result
- Exceptions in middleware propagate normally

Example usage:
```python
def log_middleware(ctx, cmd, *args, **kwargs):
    print("Before command")
    result = ctx.invoke(cmd, *args, **kwargs)
    print("After command")
    return result

@click.command(middleware=[log_middleware])
def hello():
    print("Hello World")

# Output when run:
# Before command
# Hello World
# After command
```

Edge cases:
1. If middleware list is empty or None, behave exactly as before
2. If middleware modifies args/kwargs, those changes propagate to subsequent middleware and final command
3. If middleware raises an exception, it propagates up normally
4. Multiple middleware execute in the order provided
5. Middleware functions must be callable or TypeError is raised
6. Backwards compatibility is preserved - existing code without middleware continues to work identically

The implementation should modify the command callback to create a middleware chain when middleware functions are provided, while maintaining all existing functionality and performance when no middleware is used.
