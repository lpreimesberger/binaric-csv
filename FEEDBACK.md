# Binaric friction log (binaric-csv)

Observed while building binaric-csv with `binaric 0.1+DEV`. Each item says what
happened and what I did about it. Items are ordered by how much they cost.

## 1. `binaric store run` is about 20x slower than `binaric run` on a bundle
- Symptom: a byte-scanning theta loop (one `csv_step` call per byte) took about
  350 microseconds per byte through `store run`. An 85 KB validate took about
  30 s, and a 16 KB validate took 5.7 s.
- The same graphs exported to a bundle and run with `binaric run <file.bnr>
  --root <name> --engine interp` took 0.23 s for 16 KB, about 1.2 s for 85 KB.
- Cost: the first oracle run (store run based) took 9m40s and an 85 KB call
  stalled past 2 minutes.
- Fix in the oracle: export the temporary store with `binaric store export --all`
  and call `binaric run <bundle> --engine interp`. The oracle now takes 61 s.
- Suggestion: say in the skill that `store run` is the slow path, and that large
  inputs should go through a bundle.

## 2. `binaric check` dumps the whole graph on success
- `binaric check <file>` prints the full canonical `(program ...)` text to stdout,
  even when the check passes. The verdict is buried. `project check` is clean and
  easy to read, so I relied on that.
- Suggestion: print only the BLAKE3 line and the verdict by default, and put the
  graph behind `--graph` or `--print`.

## 3. `project test` asserts only `results[0]`
- Every expectation (`expect_bool`, `expect_i64`, `expect_str`, `expect_bytes`)
  reads `results[0]`. Functions that return `(bool ok, str value)` can only be
  checked on the bool. Testing the value needs a wrapper program that returns just
  the value.
- I added `test/test_*.sexpr` wrappers for `csv_cell_get`, `csv_row_get`,
  `csv_field_get`, `csv_row_count` and `csv_field_count`, and added direct
  `expect_bool` tests on each public root.
- Suggestion: add `expect_results: [...]` (or an index, such as `expect_str_at: 1`) so
  a test can check any result.

## 4. Test roots are looked up in the store, not in `roots`
- `binaric.json` `roots` holds only the 8 public roots, as the spec requires. The
  test wrappers are not in `roots`, but `project test` still ran them, because
  they are in the store after `import-dir`. This works, but the rule is not
  written down.

## 5. `theta` runs at least once, so every scan needs an empty-input guard
- For an empty document, the first iteration still runs, so the body must tolerate
  `pos >= len`. My pattern: `(bytes_at b pos)` returns `(false, 0)`, every state
  update is `(select ok new old)`, and the continuation is `lt(pos+1, n)`. The
  The skill says this. I caught a placeholder flag (always false, which would stall
  the state machine silently) by reading my own draft, not from the checker:
  `check` accepts it, and it only shows up at run time.
- Suggestion: a checker warning for a theta whose state is not gated on an in-range
  flag would help.

## 6. Multi-output primitives must be statement-level (no nesting)
- `bytes_at`, `buf_set` and `buf_new` appear only as `((%a %b) (prim ...))` bindings.
  The rule is in the skill, and the parse error pointed at the right place. Keeping
  them outside nested expressions cost some verbosity, but nothing else.

## 7. Hex literals must have an even digit count
- `#x"..."` with an odd count gave `line 32:22: hex literal ... must have an even
  number of digits`. The message was clear. I generated the 40-byte transition
  table with Python, because hand-typing it went wrong.

## 8. Argument size limit for `store run` and `run`
- Each command-line argument is capped by the kernel at about 128 KiB
  (MAX_ARG_STRLEN). The big-input oracle tests stay under that: about 89 KB
  files and a 90 KB quoted field. Anything larger would need a file-based input
  path.

## 9. Rust `Debug` result format
- `store run` and `run` print results as Rust `Debug` text, for example
  `Str("x\ny")`. A caller must decode that escaping (`\n`, `\"`, `\u{...}`) to
  recover the value. The oracle has a small decoder for it.
- Suggestion: add `--results json` to emit typed JSON values.

## 10. Not a problem, but worth knowing: `$(...)` in shell strips newlines
- A probe passed `"$(printf "a\n")"` and saw `nend=0`. The shell removed the
  trailing newline, not Binaric. The oracle passes arguments from Python, so the
  bytes arrive exactly.
