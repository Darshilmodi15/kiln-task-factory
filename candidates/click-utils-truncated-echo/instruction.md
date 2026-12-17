# `echo_truncated` — Truncating Echo Helper for Click

## Overview

Add a new public function `echo_truncated` to `src/click/utils.py`. This function wraps `click.echo` but truncates each line of the message to a configurable maximum width, appending a customizable ellipsis string when truncation occurs.

## File and Symbol

**File:** `src/click/utils.py`

**New public function:**

```python
def echo_truncated(
    message: str | None = None,
    max_width: int = 80,
    ellipsis: str = "...",
    file: t.IO[t.Any] | None = None,
    nl: bool = True,
    err: bool = False,
    color: bool | None = None,
) -> None:
```

This function must also be exported from `src/click/__init__.py` so it is accessible as `click.echo_truncated`.

## Behavior

1. **`message` is `None`:** Call `echo(None, file=file, nl=nl, err=err, color=color)` directly and return. No truncation logic is applied.

2. **`message` is a non-`None` string:** Split the message on `"\n"` to obtain individual lines. Truncate each line independently according to the rules below, then rejoin with `"\n"` and pass the result to `echo(...)` with the same `file`, `nl`, `err`, and `color` arguments.

3. **Per-line truncation rules:**
   - If `len(line) <= max_width`: output the line unchanged (no ellipsis added).
   - If `len(line) > max_width`: replace the line with `line[:max_width - len(ellipsis)] + ellipsis`.
   - Special case — if `max_width <= len(ellipsis)`: the truncated line is just `ellipsis` (the slice `line[:max_width - len(ellipsis)]` produces an empty string or a negative-index slice, so the result is always exactly `ellipsis`).

4. **`ellipsis` longer than `max_width`:** Raise `ValueError` with the exact message:
   ```
   "ellipsis length must not exceed max_width"
   ```
   This check is performed before any line processing.

5. **All other parameters** (`file`, `nl`, `err`, `color`) are forwarded unchanged to `echo`.

## Parameter Details

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `message` | `str \| None` | `None` | The message to print. `None` passes through to `echo` unchanged. |
| `max_width` | `int` | `80` | Maximum number of characters per line before truncation. |
| `ellipsis` | `str` | `"..."` | String appended to truncated lines. |
| `file` | `t.IO[t.Any] \| None` | `None` | Output file; forwarded to `echo`. |
| `nl` | `bool` | `True` | Whether to append a newline; forwarded to `echo`. |
| `err` | `bool` | `False` | Write to stderr; forwarded to `echo`. |
| `color` | `bool \| None` | `None` | Force color on/off; forwarded to `echo`. |

## Usage Examples

```python
import click

# Basic truncation at default 80 chars
click.echo_truncated("A" * 100)
# Output: "AAAA...AAAA..." (80 chars total, last 3 are "...")

# Custom max_width and ellipsis
click.echo_truncated("Hello, World!", max_width=10, ellipsis="…")
# Output: "Hello, Wo…"  (10 chars total)

# Exact width — no truncation
click.echo_truncated("Hello", max_width=5)
# Output: "Hello"

# Multi-line: each line truncated independently
click.echo_truncated("short\n" + "x" * 100, max_width=10)
# Output: "short\nxxxxxxx..."

# None message
click.echo_truncated(None)
# Behaves exactly like click.echo(None)

# ValueError when ellipsis exceeds max_width
click.echo_truncated("text", max_width=2, ellipsis="...")
# Raises ValueError: "ellipsis length must not exceed max_width"

# max_width == len(ellipsis): line becomes just the ellipsis
click.echo_truncated("Hello", max_width=3, ellipsis="...")
# Output: "..."
```
