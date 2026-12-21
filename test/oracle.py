#!/usr/bin/env python3
# Copyright (c) 2026 Creative Artistic Technology Camp
# SPDX-License-Identifier: MIT
"""Oracle for binaric-csv.

Compares the Binaric CSV library against:
  * Python's csv.reader / csv.writer (ground truth for valid documents), and
  * an independent regex encoding of the strict rules in README.md (validity).

Isolation: the library is imported into a temporary store that is deleted on
exit. The `binaric` CLI is invoked from PATH. The project's .binaric/ is never
read or written.

Run:  python3 test/oracle.py
"""

import atexit
import csv
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BINARIC = "binaric"

csv.field_size_limit(10**8)

# ---------------------------------------------------------------- store setup

if shutil.which(BINARIC) is None:
    sys.exit("oracle: 'binaric' not found on PATH")

TMP = tempfile.mkdtemp(prefix="binaric-csv-oracle-")
STORE = os.path.join(TMP, "store")
atexit.register(shutil.rmtree, TMP, True)

BUNDLE = os.path.join(TMP, "binaric-csv.bnr")
for _argv in (
    [BINARIC, "project", "import-dir", os.path.join(REPO, "lib"), "--store", STORE],
    [BINARIC, "store", "export", "--all", "-o", BUNDLE, "--store", STORE],
):
    _p = subprocess.run(_argv, capture_output=True, text=True)
    if _p.returncode != 0:
        sys.exit("oracle: setup failed (%s): %s" % (_argv[2], _p.stderr))


# ------------------------------------------------------------- binaric calls

def decode_result(r):
    """Decode one `binaric store run` result string (Rust Debug form)."""
    if r == "Bool(true)":
        return True
    if r == "Bool(false)":
        return False
    m = re.fullmatch(r"I64\((-?\d+)\)", r)
    if m:
        return int(m.group(1))
    if r.startswith('Str("') and r.endswith('")'):
        body = r[len('Str("'):-len('")')]
        out, i = [], 0
        simple = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"', "'": "'", "0": "\0"}
        while i < len(body):
            c = body[i]
            if c != "\\":
                out.append(c)
                i += 1
                continue
            nxt = body[i + 1]
            if nxt == "u":
                j = body.index("}", i + 3)
                out.append(chr(int(body[i + 3:j], 16)))
                i = j + 1
            else:
                out.append(simple[nxt])
                i += 2
        return "".join(out)
    raise ValueError("unrecognised result: %r" % r)


RESULT_TOKEN = re.compile(r'Bool\((true|false)\)|I64\((-?\d+)\)|Str\("(?:[^"\\]|\\.)*"\)')


def call(root, *args):
    """Run a public root from the temporary bundle; return its decoded results.

    The bundle is run with the interpreter engine: `binaric store run` on the
    same graphs is about 20x slower for byte-scanning inputs.
    """
    argv = [BINARIC, "run", BUNDLE, "--root", root, "--engine", "interp",
            "--fuel", "unlimited", "--"]
    for a in args:
        if isinstance(a, bool):
            argv.append("true" if a else "false")
        else:
            argv.append(str(a))
    p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError("run %s failed: %s" % (root, p.stderr[-400:]))
    lines = [ln for ln in p.stderr.splitlines() if ln.startswith("results=[")]
    if not lines:
        raise RuntimeError("no results line for %s: %r" % (root, p.stderr[-200:]))
    body = lines[-1][len("results=["):-1]
    return [decode_result(m.group(0)) for m in RESULT_TOKEN.finditer(body)]


# ---------------------------------------------------------------- references

def py_rows(doc):
    """Python csv.reader rows with the library's empty-line rule: [] -> [""]."""
    rows = list(csv.reader(io.StringIO(doc, newline=""), dialect="excel"))
    return [r if r else [""] for r in rows]


def py_writer_line(fields):
    buf = io.StringIO()
    csv.writer(buf, dialect="excel").writerow(fields)
    return buf.getvalue()[:-2]  # strip the \r\n terminator


# Independent statement of the rules (see README.md).
_FIELD = r'(?:"(?:[^"]|"")*"|[^",\r\n]*)'
_REC = _FIELD + r'(?:,' + _FIELD + r')*'
_DOC = r'(?:' + _REC + r'(?:(?:\r\n|\n)' + _REC + r')*(?:\r\n|\n)?)?'
_DOC_RE = re.compile(_DOC, re.DOTALL)


def regex_valid(doc):
    return _DOC_RE.fullmatch(doc) is not None


# --------------------------------------------------------------- case checks

def expect_invalid(doc):
    (ok,) = call("csv_validate", doc)
    cok, cnt = call("csv_row_count", doc)
    found, _ = call("csv_row_get", doc, 0)
    assert ok is False, "validate should be false"
    assert (cok, cnt) == (False, 0), "row_count should be (false, 0): %r" % ((cok, cnt),)
    assert found is False, "row_get should be not found"


def expect_valid(doc, full=True):
    (ok,) = call("csv_validate", doc)
    assert ok is True, "validate should be true"
    rows = py_rows(doc)
    cok, cnt = call("csv_row_count", doc)
    assert (cok, cnt) == (True, len(rows)), "row_count %r != %d" % ((cok, cnt), len(rows))
    row_ids = range(len(rows)) if full else sorted({0, len(rows) // 2, len(rows) - 1})
    for i in row_ids:
        found, raw = call("csv_row_get", doc, i)
        assert found is True, "row_get %d not found" % i
        nok, nf = call("csv_field_count", raw)
        assert (nok, nf) == (True, len(rows[i])), "field_count %r for %r" % ((nok, nf), raw)
        cols = range(len(rows[i])) if full else sorted({0, len(rows[i]) - 1})
        for j in cols:
            fo, v = call("csv_field_get", raw, j)
            assert (fo, v) == (True, rows[i][j]), "field_get(%d,%d) %r != %r" % (i, j, v, rows[i][j])
            fo, v = call("csv_cell_get", doc, i, j)
            assert (fo, v) == (True, rows[i][j]), "cell_get(%d,%d) %r != %r" % (i, j, v, rows[i][j])
        fo, _ = call("csv_field_get", raw, len(rows[i]))
        assert fo is False, "field_get past end should be not found"
    found, _ = call("csv_row_get", doc, len(rows))
    assert found is False, "row_get past end should be not found"


# Explicit cases.
VALID_CASES = [
    "", "a", "a\n", "a\r\n", "a,b\n", "a,b\r\n", "a,b", "a\nb\n", "a\r\nb\r\n",
    "a\nb\r\n", "a\r\nb\n", "\n", "\r\n", "\n\n", "\n\n\n", "a\n\nb\n", "a\n\n",
    ",a,", ",a", "a,", ",,", ",,\n", "\n,a\n", ",a,\r\n", "a,,b\n",
    '""', '"",""\n', '"a,b"\n', '"a""b"\n', '"a""""b"\n', '"a\nb"\n', '"a\r\nb"\r\n',
    '"\n"\n', '"a\r"\n', '"\r\n"', '"""a"""\n', '""""\n', '""""""\n', '"a"""\n',
    "x,\"multi\nline\",z\n", "\u00e9,\u00fc\n", "\U0001F600,\"\U0001F642,\U0001F643\"\n",
    "\u65e5\u672c,\u8a9e\r\n", "a,b\nc,d,e\n", "1\n2,3\n4,5,6,7\n",
    '"quoted",unquoted,""\n', "a b,c d\n", " a,b\n", "tab\tsep\n", "semi;colon\n",
    '"a""b","c""d"\n', "x,y\r\n\r\n", '"\t"\n', "a\n\n\n", '"a\n\n"\n',
    '"""x"""\n', "a,b\r\nc,d\r\n", "a,b\r\n\r\nc,d",
]

INVALID_CASES = [
    '"abc', '"a"b', 'a"b', '"a" \n', 'a,"b" ,c', '"a""', '"x""\n', 'a\rb', 'a\r', '\r',
    '"a"\r', '"a"x,y\n', '""""x', 'a,b"c\n', '"a\n', '"', '""x', '"a\n"b',
    'a\n"b', 'x\r\r\n', '"a"""b"', 'x,"y', '"a",b"\n', "a\r\n\rb",
]


def case_list():
    """Return (name, doc, expected_valid) for all explicit and generated cases."""
    cases = [("valid#%d" % i, d, True) for i, d in enumerate(VALID_CASES)]
    cases += [("invalid#%d" % i, d, False) for i, d in enumerate(INVALID_CASES)]

    rnd = random.Random(20260621)
    alphabet = ["a", "b", ",", '"', "\r", "\n", " ", "\u00e9", "\U0001F600", "\t", "7"]
    # Random noise documents: validity decided by the regex reference.
    for i in range(60):
        n = rnd.randint(0, 12)
        doc = "".join(rnd.choice(alphabet) for _ in range(n))
        cases.append(("noise#%d" % i, doc, regex_valid(doc)))
    # Constructed valid documents (ragged rows, quoted specials) via csv.writer.
    for i in range(40):
        rows = []
        for _ in range(rnd.randint(1, 4)):
            rows.append([
                "".join(rnd.choice(alphabet[:-2]) for _ in range(rnd.randint(0, 5)))
                for _ in range(rnd.randint(1, 4))
            ])
        buf = io.StringIO()
        w = csv.writer(buf, dialect="excel")
        for r in rows:
            w.writerow(r)
        doc = buf.getvalue()
        if rnd.random() < 0.5:
            doc = doc[:-2]  # drop the final \r\n: EOF terminates the last record
        cases.append(("built#%d" % i, doc, True))
    return cases


def check_case(item):
    name, doc, expected = item
    try:
        valid = regex_valid(doc)
        if valid != expected:
            raise AssertionError("test-table expectation disagrees with regex reference")
        (ok,) = call("csv_validate", doc)
        if ok != expected:
            raise AssertionError("binaric validate=%r, expected %r" % (ok, expected))
        if expected:
            full = len(doc) <= 400
            expect_valid(doc, full=full)
        else:
            expect_invalid(doc)
        return name, True, ""
    except Exception as e:  # noqa: BLE001 - report and continue
        return name, False, "%s: %r" % (type(e).__name__, str(e)[:300])


# ------------------------------------------------------------ round trips

def roundtrip_check(matrix):
    lines = []
    for fields in matrix:
        acc = ""
        for j, f in enumerate(fields):
            (esc,) = call("csv_escape_field", f)
            (acc,) = call("csv_join_row", acc, esc, j == 0)
        lines.append(acc)
        # Escaping must match Python's minimal quoting, except a lone "" field
        # (a row of one empty field is an empty line, which Python writes as "").
        if not (len(fields) == 1 and fields[0] == ""):
            assert acc == py_writer_line(fields), "escape/join %r != csv.writer %r" % (
                acc, py_writer_line(fields))
    doc = "\r\n".join(lines) + "\r\n"
    rows = py_rows(doc)
    assert rows == [list(r) for r in matrix], "python round trip %r" % (rows,)
    (ok,) = call("csv_validate", doc)
    assert ok is True, "round-trip doc should be valid"
    for i, fields in enumerate(matrix):
        for j, f in enumerate(fields):
            fo, v = call("csv_cell_get", doc, i, j)
            assert (fo, v) == (True, f), "cell_get round trip (%d,%d) %r != %r" % (i, j, v, f)


def roundtrip_cases():
    rnd = random.Random(7)
    alphabet = ["a", " ", ",", '"', "\r", "\n", "\u00e9", "\U0001F600", "x"]
    out = []
    for i in range(30):
        matrix = []
        for _ in range(rnd.randint(1, 3)):
            matrix.append([
                "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 6)))
                for _ in range(rnd.randint(1, 4))
            ])
        out.append(("roundtrip#%d" % i, matrix))
    out.append(("roundtrip-empty-field", [[""], ["", ""], ["x", ""]]))
    out.append(("roundtrip-quotes-only", [['"', '""', '"a"']]))
    return out


def run_roundtrip(item):
    name, matrix = item
    try:
        roundtrip_check(matrix)
        return name, True, ""
    except Exception as e:  # noqa: BLE001
        return name, False, "%s: %r" % (type(e).__name__, str(e)[:300])


# ------------------------------------------------------------- large inputs

def big_tests():
    results = []

    def record(name, fn):
        try:
            fn()
            results.append((name, True, ""))
        except Exception as e:  # noqa: BLE001
            results.append((name, False, "%s: %r" % (type(e).__name__, str(e)[:300])))

    # 1. A CSV document larger than 80 KiB with many rows and some multi-line cells.
    def big_file():
        rows = []
        for i in range(2700):
            cell3 = 'q"%d, line' % i + ("\r\nmore" if i % 100 == 0 else "")
            rows.append('%d,name_%d,"%s",%s' % (i, i, cell3.replace('"', '""'), "x" * (i % 7)))
        doc = "\n".join(rows) + "\n"
        assert len(doc.encode()) > 80 * 1024, "fixture too small: %d" % len(doc.encode())
        assert len(doc.encode()) < 128 * 1024, "fixture exceeds one argv string"
        (ok,) = call("csv_validate", doc)
        assert ok is True, "big file should validate"
        assert call("csv_row_count", doc) == [True, 2700], "big file row count"
        last = len(rows) - 1
        found, raw = call("csv_row_get", doc, last)
        assert (found, raw) == (True, rows[last]), "big file last raw row"
        assert call("csv_field_count", raw) == [True, 4], "big file field count"
        for i in (0, 100, 1000, last):
            assert call("csv_cell_get", doc, i, 2) == [True, 'q"%d, line' % i + ("\r\nmore" if i % 100 == 0 else "")], "big cell %d" % i
    record("big_csv_file_over_80KiB", big_file)

    # 2. A quoted field larger than 80 KiB, full of doubled quotes and CRLF.
    def big_quoted():
        value = ('ab"c,\r\nd' * 14000)[:90000]
        escaped = '"' + value.replace('"', '""') + '"'
        doc = escaped + ",tail\n"
        assert len(doc.encode()) < 128 * 1024, "fixture exceeds one argv string"
        (ok,) = call("csv_validate", doc)
        assert ok is True, "big quoted field should validate"
        assert call("csv_cell_get", doc, 0, 0) == [True, value], "big quoted field value"
        assert call("csv_cell_get", doc, 0, 1) == [True, "tail"], "tail field"
        (esc,) = call("csv_escape_field", value)
        assert esc == escaped, "big escape output (%d bytes) mismatch" % len(esc)
        assert [list(r) for r in py_rows(doc)] == [[value, "tail"]], "python agrees"
    record("big_quoted_field_over_80KiB", big_quoted)

    # 3. A large quoted field with no doubled quotes (single-chunk path).
    def big_plain_quoted():
        value = "p" * 85000
        doc = '"' + value + '"\n'
        assert call("csv_cell_get", doc, 0, 0) == [True, value], "big plain quoted"
    record("big_quoted_field_no_escapes", big_plain_quoted)

    # 4. A large unquoted field.
    def big_unquoted():
        value = "u" * 85000
        doc = value + ",z\n"
        assert call("csv_cell_get", doc, 0, 0) == [True, value], "big unquoted"
    record("big_unquoted_field", big_unquoted)

    return results


# -------------------------------------------------------------------- main

def main():
    items = case_list()
    print("cases: %d (explicit valid %d, explicit invalid %d, noise and built)"
          % (len(items), len(VALID_CASES), len(INVALID_CASES)))
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(check_case, items))
        results += list(ex.map(run_roundtrip, roundtrip_cases()))
    bigs = big_tests()
    results += bigs
    rts = roundtrip_cases()

    failures = [r for r in results if not r[1]]
    for name, ok, msg in results:
        if not ok:
            print("FAIL %s: %s" % (name, msg))
    passed = len(results) - len(failures)
    print("passed %d / %d" % (passed, len(results)))
    print("  parse/validate cases: %d, round trips: %d, big inputs: %d"
          % (len(items), len(rts), len(bigs)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
