Implement stream tee support in `CliRunner` for pallets/click 8.5.1.

### Requirements

1. **API Signature Update**:
   Update `CliRunner.invoke` to accept an optional `tee_stream: t.Optional[t.IO[str]] = None` parameter:
   ```python
   def invoke(
       self,
       cli: Command,
       args: str | cabc.Sequence[str] | None = None,
       input: str | bytes | t.IO[t.Any] | None = None,
       env: cabc.Mapping[str, str | None] | None = None,
       catch_exceptions: bool | None = None,
       color: bool = False,
       tee_stream: t.IO[str] | None = None,
       **extra: t.Any,
   ) -> Result:
   ```

2. **Isolation and Stream Tee Behavior**:
   - When `tee_stream` is provided, all terminal output (the mixed output stream, or standard output/error depending on how output is written) must be simultaneously captured in the `Result` and written/tee'd to `tee_stream`.
   - Specifically, whenever content is written to the terminal output (or when using teeing stream wrappers), it is also flushed/written to `tee_stream`.
   - Implement `BytesIOCopy` or a tee-aware wrapping stream / `StreamMixer` integration or proxy so that `tee_stream.write(...)` and `tee_stream.flush()` are invoked appropriately.
   - Respect edge cases:
     - Closed or unwritable `tee_stream`: if `tee_stream` is closed or raises an exception on write/flush (such as `ValueError` on closed file or `io.UnsupportedOperation`), handle or let standard stream errors propagate appropriately, or ensure robust behavior.
     - Teeing output when `mix_stderr` is not applicable or when separate streams are written. `StreamMixer` accumulates all output in `output` (and `output_bytes`), so teeing the mixed output stream (or teeing writes to `stream_mixer.output` or wrapping the output stream) guarantees complete capture.
     - Unicode/encoding handling: If `tee_stream` expects text strings (or binary), handle writing appropriately (since Click's `_NamedTextIOWrapper` or `StreamMixer` deals with bytes/text, ensure text written via `sys.stdout` / `sys.stderr` or mixed output is correctly encoded/decoded or written to `tee_stream` as text/bytes).

3. **Constraints**:
   - Preserve 100% backwards compatibility with all existing click tests.
   - Do NOT add new top-level stdlib imports to `src/click/testing.py`.
   - Never touch `click.edit` or `Editor`.
