Add a new utility function `load_cli_resource` to `src/click/utils.py` that allows loading resource files relative to a CLI application's package root. This enables packaging CLIs with embedded assets like configuration files or templates.

The function signature is:
```python
def load_cli_resource(resource_path: str, package_root: Optional[str] = None) -> str
```

Parameters:
- `resource_path`: A path to the resource file, relative to the package root. Must not contain path traversal sequences like "../".
- `package_root`: Optional absolute path to the package root directory. If not provided, it's automatically determined by finding the directory containing the calling module's file.

Behavior:
1. If `package_root` is not provided, determine it by inspecting the call stack to find the file of the calling module and using its directory.
2. Validate that `resource_path` is a relative path and does not attempt path traversal (must not contain "..").
3. Construct the absolute path by joining `package_root` and `resource_path`.
4. Read and return the contents of the file as a string.
5. Raise `ValueError` with message "Invalid resource path: ../ is not allowed" if path traversal is detected.
6. Raise `ValueError` with message "Could not determine package root automatically" if automatic determination fails.
7. Raise `FileNotFoundError` with message "Resource file not found at {absolute_path}" if the file doesn't exist.

Example usage:
```python
# Load a config file from the same package as the calling module
content = load_cli_resource("templates/config.ini")

# Load a resource with explicit package root
content = load_cli_resource("data/schema.json", "/usr/local/lib/mycli")
```
