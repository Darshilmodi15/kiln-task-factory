Implement positional argument group markers in `OptionParser` within `src/click/parser.py`.

### Public API & Signature
Add the following method to `_OptionParser`:
- `add_argument_marker(self, marker: str = "---") -> None`

### Behavior & Parsing Rules
1. When an argument marker (e.g., `---` or any custom string registered via `add_argument_marker`) is encountered during option processing (`_process_args_for_options`), it acts as a boundary.
2. The marker token itself is consumed and discarded (not added to `state.largs` or options).
3. Unlike `--` (which stops option processing and leaves remaining tokens in `rargs` to be unpacked as positional arguments), encountering a custom argument marker stops option processing AND immediately flushes all remaining arguments from `state.rargs` into `state.largs` verbatim without any further option parsing or argument unpacking.
4. If multiple argument markers are registered, any of them trigger this stopping and flushing behavior.
5. If a marker appears at the start of command arguments, it halts option processing immediately and places all subsequent tokens into `state.largs`.

### Edge Cases
- **Multiple occurrences**: When multiple distinct markers are added, any matching marker token halts option processing and flushes remaining rargs.
- **Marker at start**: If the very first argument is a marker, all subsequent arguments are placed directly into `state.largs`.
- **Interaction with standard stop-token (`--`)**: The standard `--` stop-token continues to function normally (stopping options without flushing remaining rargs into largs prematurely), alongside any custom argument markers.
