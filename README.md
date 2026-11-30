# fortran-audit

[![tests](https://github.com/nishasinghkuntal/fortran-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/nishasinghkuntal/fortran-audit/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Find the latent bugs in legacy Fortran before they find you.**

There are millions of lines of FORTRAN 77 still in production — in climate models,
reactor codes, CFD solvers, seismic processing, actuarial engines and risk systems.
Most of it compiles without a single warning. That is not the same as being correct.

`fortran-audit` scans a Fortran codebase and reports the constructs that change the
answer, get deleted from the standard, or make the code impossible to parallelise —
then estimates how much work clearing them would be.

Zero dependencies. Pure Python standard library. Runs on anything with Python 3.9+.

---

## The problem, in one line of real code

```fortran
      TOTALSQUAREDACCUMULATOR = TOTAL * TOTAL + SCRATCH * SCRATCH + SCRATCH
```

That line is 75 columns wide. In fixed-form Fortran the compiler stops reading at
column 72, discards `TCH`, and silently builds this instead:

```fortran
      TOTALSQUAREDACCUMULATOR = TOTAL * TOTAL + SCRATCH * SCRATCH + SCRA
```

`SCRA` is a brand-new implicitly-typed variable holding zero. The program compiles
without warnings, runs to completion, and prints a wrong number — forever.

`gfortran -std=legacy -Wall` says nothing. `fortran-audit` flags it as **critical**.

## Install

```bash
pip install fortran-audit
```

Or run it straight from a clone, with no install at all:

```bash
git clone https://github.com/nishasingh/fortran-audit && cd fortran-audit
PYTHONPATH=src python3 -m fortran_audit ./path/to/your/code
```

## Use

```bash
fortran-audit ./src
fortran-audit ./src --html report.html          # shareable, self-contained
fortran-audit ./src --json findings.json        # for your own tooling
fortran-audit ./src --min-severity high --fail-on high   # for CI

# Stop guessing the source form where you already know it
fortran-audit ./src --fixed-form 'src/legacy/*.F' --free-form 'src/modern/*.F'
```

### Declaring the source form

Form detection is a heuristic. Where you already know how a file is compiled,
say so and remove the guesswork — useful in CI, where a detection change between
releases would otherwise move your results:

```bash
fortran-audit ./src --fixed-form '*.F'                    # all .F are fixed
fortran-audit ./src --fixed-form '*.F' --free-form 'new/*.F'   # except these
```

Later patterns win, so a broad rule can be narrowed by a specific one. Patterns
match the path as written, the resolved path, and the bare filename.

### Tracking findings between runs

Every finding in `--json` output carries a stable `id`:

```json
{ "id": "a3f91c80b2d4", "rule": "F012", "path": "src/solve.f", "line": 412, ... }
```

The id is derived from the rule, the file and the offending source text — **not
the line number** — so inserting a line above a finding does not make it look
like the old one disappeared and a new one appeared. Diff the id sets of two
runs to see what genuinely changed.

```
  fortran-audit  ·  ./src
  ────────────────────────────────────────────────────────────────────
  1 file · 44 lines of code · 2 program units · 1 fixed-form

  Modernisation risk   F   score 100/100    estimated remediation 7 hours

  critical      1  ██··························
      high      8  ████████████················
    medium      8  ████████████················
       low      1  ██··························

  Findings by rule
  ────────────────────────────────────────────────────────────────────
  F002      high      2×  Program unit has no IMPLICIT NONE
  F013    medium      2×  Non-standard type size declaration (REAL*8)
  F001  critical      1×  Code silently truncated past column 72
  F005      high      1×  EQUIVALENCE aliases two names onto one memory location
  F012      high      1×  COMMON block (global mutable state)
  ...
```

## What it checks

Severity is about **risk of a wrong answer**, not style. A silent numerical bug
outranks an unfashionable construct every time.

| Rule | Severity | Finding |
|------|----------|---------|
| F001 | critical | Code silently truncated past column 72 |
| F002 | high | Program unit has no `IMPLICIT NONE` |
| F003 | high | Initialised local has an implicit `SAVE` |
| F004 | medium | Exact equality test against a floating-point literal |
| F005 | high | `EQUIVALENCE` aliases two names onto one memory location |
| F006 | high | `ENTRY` statement (deleted in F2018) |
| F007 | high | `PAUSE` statement (deleted from the standard) |
| F008 | medium | Hollerith constant (deleted from the standard) |
| F009 | high | Arithmetic `IF` (deleted in F2018) |
| F010 | medium | Computed `GOTO` |
| F011 | high | Assigned `GOTO` (deleted from the standard) |
| F012 | high | `COMMON` block (global mutable state) |
| F013 | medium | Non-standard type size (`REAL*8`) |
| F014 | medium | Assumed-size array dummy argument |
| F015 | medium | No `INTENT` on any dummy argument |
| F016 | medium | `EXTERNAL` procedure with no explicit interface |
| F017 | medium | Two `DO` loops share a terminating label |
| F018 | low | Fixed-form source |
| F019 | medium | Dense unstructured `GOTO` in one procedure |
| F020 | medium | Procedure too large to unit test |
| F021 | high | Explicit `IMPLICIT` typing rule |

Three of these — F003, F005 and F001 — are bugs that produce wrong numbers while
the compiler stays silent. Those are the ones worth reading first.

### Why `IMPLICIT NONE` matters more than it sounds

```fortran
      VELOCITY = 0.0
      DO I = 1, N
         VELOICTY = VELOCITY + A(I) * DT     ! typo
      END DO
      WRITE(6,*) VELOCITY                    ! prints 0.0
```

Without `IMPLICIT NONE`, `VELOICTY` is not an error. It is a new variable. The loop
runs, the typo'd variable accumulates, and the answer is zero. This has caused
retracted papers.

## Use it in CI

```yaml
- name: Audit Fortran
  run: |
    pip install fortran-audit
    fortran-audit ./src --min-severity high --fail-on critical
```

`--fail-on` sets the exit code, so you can ratchet: fail on `critical` today,
tighten to `high` once the backlog is clear.

## Scope and honesty about it

This is a **heuristic line-oriented analyser**, not a compiler front end. It does not
build a full parse tree, resolve names, or follow `INCLUDE` files. That is a
deliberate trade: it runs on any codebase in seconds, with no build system, no
compiler flags, and no dependencies — which means it actually gets run.

The consequence is that it can miss things and can occasionally misread unusual
formatting. Every finding cites a file and line so you can check it. Treat the
output as a prioritised reading list, not a verdict.

Known limitations:

- Source form is inferred from the file, not from your build system. A `.F` file
  compiled with `-ffree-form` is detected as free form (many overflowing lines
  give it away), but a fixed-form file with three or more genuinely truncated
  lines can be misread as free — suppressing those findings rather than inventing
  them. Erring this way is deliberate: the opposite mistake buries every real
  finding under thousands of false criticals.
- `INCLUDE` files are not expanded, so declarations arriving via `INCLUDE` are invisible.
- Preprocessor directives (`#ifdef`) are not evaluated; both branches are read as text.
- F015 (`INTENT`) inspects only the first 80 lines of a procedure.

## Contributing

New rules are welcome, especially ones that catch silent numerical wrongness.
A rule is a single function in `src/fortran_audit/rules.py` decorated with `@rule`,
plus a case in `tests/fixtures/legacy.f` and an assertion in `tests/test_audit.py`.

```bash
python3 -m unittest discover -s tests -v
```

The fixtures are synthetic and compile under `gfortran -std=legacy`; please keep it
that way, so the test corpus stays honest.

## Licence

MIT.
