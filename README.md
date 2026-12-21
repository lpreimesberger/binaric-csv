# binaric-csv

A pure [Binaric](https://github.com/) CSV library: an RFC 4180 parser, validator,
cell accessor and field escaper. Every public root has effects `[]` and entry
caps `[]`, so it runs anywhere a Binaric bundle runs, with no capabilities and
no external dependencies. All code is Binaric `.sexpr` (RVSDG graphs).

License: MIT. Copyright (c) 2026 Creative Artistic Technology Camp.

## Public API

| Root | Signature | Returns |
| --- | --- | --- |
| `csv_validate` | `(str doc)` | `(bool ok)` |
| `csv_row_count` | `(str doc)` | `(bool ok, i64 count)` |
| `csv_row_get` | `(str doc, i64 row_idx)` | `(bool found, str raw_row)` |
| `csv_field_count` | `(str raw_row)` | `(bool ok, i64 count)` |
| `csv_field_get` | `(str raw_row, i64 col_idx)` | `(bool found, str value)` |
| `csv_cell_get` | `(str doc, i64 row_idx, i64 col_idx)` | `(bool found, str value)` |
| `csv_escape_field` | `(str field)` | `(str)` |
| `csv_join_row` | `(str acc, str escaped_field, bool is_first)` | `(str)` |

Indices are 0-based. Internal helpers (`csv_step`, `csv_stats`, `csv_rec_span`,
`csv_fld_span`, `csv_field_value`, `csv_unescape`, `csv_escape_bytes`,
`csv_needs_quote`) are not exported.

## Format rules

These are the rules the library implements. They are strict RFC 4180 except
where noted.

- **Records** are separated by `\r\n` or `\n`. Mixed line endings are allowed.
  A bare `\r` outside quotes is invalid.
- **Trailing newline.** A single newline at end of input terminates the final
  record. It does not add a phantom empty record.
- **Empty document.** `""` has 0 records: `csv_row_count("") = (true, 0)`.
- **Empty lines** between records are a one-field record `[""]`. This differs
  from Python's `csv.reader`, which yields `[]` for an empty line. The oracle
  maps `[]` to `[""]`.
- **Quoted fields** begin and end with `"`. Nothing may precede the opening `"`
  or follow the closing `"` in the same field. Inside quotes, `""` is a literal
  `"`. `,`, `\r` and `\n` are literal data (not delimiters).
- **Unquoted fields** may not contain `"`. They may contain any other byte
  except `,`, `\r` and `\n`.
- **Unclosed quote** at end of input is invalid.
- **Ragged rows** (rows with different field counts) are valid.
- **Single records (raw rows).** `csv_field_count` and `csv_field_get` accept
  one record only. The record may contain quoted newlines but no unquoted
  record terminator.
- **`csv_field_count("")` is `(true, 1)`.** The empty string is one record with
  one empty field. This matches `csv_row_get` on the document `"\n"`.
- **Field values** are unquoted and unescaped: `""` becomes `"`.
- **Escaping.** `csv_escape_field` wraps a field in `"..."` and doubles each
  internal `"` if it contains `,`, `"`, `\r` or `\n`. Otherwise it returns the
  field unchanged.
- **Joining.** `csv_join_row(acc, esc, true)` returns `esc`. With `is_first` false
  it returns `acc + "," + esc`. The explicit flag keeps an empty first field
  unambiguous.

## Limits

No input is capped at 64 KiB. Scans read the document with `bytes_at`, and
output is built in chunks of at most 32 KiB, which are `buf_freeze`d and joined
with `bytes_concat`. The oracle covers an 80 KiB+ file and an 80 KiB+ quoted
field.

## Published package

The library ships as one signed package in the catalog published at
<https://lpreimesberger.github.io/binaric-csv>. Trust keys are committed in
[`keys/`](keys/).

| package | effects | bundle id |
| --- | --- | --- |
| `binaric-csv` | none (pure) | `f41b735f8b1eca2614d7ffe5f7fa1668805c28c7ef1181940ca7e844314179ca` |

Record `seq` 1, license `MIT`, author fingerprint
`d330227ca04ca3303d74d0ba31b67f207725f0b8c671b6077db85fb6a218e023`.

```sh
binaric pkg search --index https://lpreimesberger.github.io/binaric-csv \
  --trust keys/catalog.bpub.json
```

## Build and test

Requires the `binaric` CLI on `PATH`.

```sh
binaric project check                 # validate the whole closure
binaric project test                  # run the native tests in binaric.json
binaric project build --all           # writes dist/binaric-csv.bnr
binaric bundle inspect dist/binaric-csv.bnr
python3 test/oracle.py                # Python csv + regex oracle, temp store
```

To import the sources into a fresh store by hand:

```sh
binaric project import-dir lib        # store in .binaric/
```

`test/oracle.py` builds its own temporary store and deletes it on exit. It
never reads or writes the project's `.binaric/`.

## Layout

```text
lib/      library sources (8 public roots + internal helpers)
test/     pure test wrappers (test_*.sexpr) and oracle.py
binaric.json
```
