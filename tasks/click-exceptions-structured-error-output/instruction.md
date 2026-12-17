# Structured Error Output Format Feature

## Overview
Add support for structured error output formats (JSON, XML) in Click exceptions to enable better integration with automated tools and improved error handling in complex CLI applications.

## Target File
`src/click/exceptions.py`

## Public API Changes

### Modified Class: `ClickException`
Update the `format_message()` method to accept a new optional parameter:

**Method Signature:**
```python
def format_message(self, format: str = 'text') -> str
```

**Parameters:**
- `format`: A string specifying the desired output format. Supported values:
  - `'text'` (default): Returns the original plain text message
  - `'json'`: Returns a JSON-formatted string containing error details
  - `'xml'`: Returns an XML-formatted string containing error details
  - Any other value: Falls back to `'text'` format

**Return Value:**
A formatted string representation of the error according to the specified format.

**Behavior:**
1. For `'text'` format: Return `self.message` unchanged (existing behavior)
2. For `'json'` format: Return a JSON object with:
   - `"error_type"`: The class name of the exception (e.g., "ClickException")
   - `"message"`: The error message
   - `"exit_code"`: The exit code associated with the exception
3. For `'xml'` format: Return an XML document with:
   - Root element `<error>`
   - Child elements: `<type>`, `<message>`, `<exit_code>`
4. For invalid format values: Fall back to `'text'` format
5. Handle Unicode characters properly in all formats
6. When nested exception data exists, serialize it appropriately in structured formats

## Edge Cases
1. Invalid format parameter should fallback to text format
2. Nested exception data should be properly serialized
3. Unicode characters in error messages should be preserved
4. Empty messages should be handled gracefully
5. Special characters in messages should be escaped properly in JSON/XML
6. Messages with HTML/XML-like content should be properly escaped in XML format

## Usage Examples
```python
# Basic usage with default text format
exc = ClickException("Something went wrong")
print(exc.format_message())  # "Something went wrong"

# JSON format
print(exc.format_message('json'))
# {"error_type": "ClickException", "message": "Something went wrong", "exit_code": 1}

# XML format
print(exc.format_message('xml'))
# <error><type>ClickException</type><message>Something went wrong</message><exit_code>1</exit_code></error>

# Invalid format falls back to text
print(exc.format_message('yaml'))  # "Something went wrong"
```
