Implement a feature in `src/click/parser.py` allowing command-line parsers to recognize custom stop-parsing tokens alongside or replacing standard double-dash (`'--'`).

### Specification

1. **API Signature / Parameter**:
   - Update `_OptionParser.__init__` to accept an optional parameter:
     `stop_tokens: t.Optional[t.Sequence[str]] = None`.
   - Store `self.stop_tokens: t.Sequence[str]` on the parser instance.
   - If `stop_tokens` is `None`, empty, or not provided, it defaults to `("--",)`. If a sequence/list of strings is provided, those strings represent the custom stop tokens recognized by the parser. Specifically, any token matching either `'--'` or any item in `stop_tokens` stops option parsing.

2. **Parser Behavior**:
   - In `_OptionParser._process_args_for_options`, when iterating through `state.rargs`, check if an argument matches any stop token (i.e. `arg == "--" or arg in self.stop_tokens`) *before* checking option prefixes or interspersed arguments.
   - Note that when a stop token is encountered, `_process_args_for_options` should return immediately, leaving the stop token itself and all remaining arguments in `state.rargs` (which are then picked up by `_process_args_for_args`), matching the exact behavior of standard `'--'`.

3. **Edge Cases**:
   - Custom stop token appears multiple times in argument stream: stops on the first occurrence.
   - Custom stop token collides with valid option flags: stop token check occurs before option prefix check.
   - Empty or `None` `stop_tokens` list defaults to standard `'--'`.
