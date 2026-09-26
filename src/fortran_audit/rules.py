"""The checks.

Each rule is a function taking a SourceFile and yielding Findings. Severity is
about *risk of a wrong answer*, not style: a silent numerical bug outranks an
unfashionable construct every time. `effort_min` is a rough per-occurrence
remediation estimate, used to total up the modernisation work.
"""

from __future__ import annotations

import re
from typing import Callable, Iterator, List

from .model import Finding, SourceFile

Rule = Callable[[SourceFile], Iterator[Finding]]
_RULES: List[Rule] = []


def rule(fn: Rule) -> Rule:
    _RULES.append(fn)
    return fn


def all_rules() -> List[Rule]:
    return list(_RULES)


def _snippet(text: str, limit: int = 96) -> str:
    s = text.strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _stmt_lines(src: SourceFile):
    """Yield only real statement lines: no comments, no blanks."""
    for ln in src.lines:
        if not ln.is_comment and not ln.blank:
            yield ln


# --------------------------------------------------------------------------
# Correctness hazards: these cause wrong numbers, not just ugly code.
# --------------------------------------------------------------------------


@rule
def truncated_past_column_72(src: SourceFile) -> Iterator[Finding]:
    """In fixed form the compiler silently discards column 73 onward."""
    if src.form != "fixed":
        return
    for ln in src.lines:
        if ln.is_comment or not ln.truncated:
            continue
        # Sequence numbers in 73-80 are a legitimate historical convention.
        if re.fullmatch(r"[\s\d]+", ln.truncated):
            continue
        # A trailing `&` past column 72 is decorative in fixed form: the real
        # continuation marker is in column 6 of the following line. Common in
        # codebases that read as free form but compile as fixed.
        if re.fullmatch(r"&\s*(!.*)?", ln.truncated.strip()):
            continue
        # A comment that *begins* past column 72 loses nothing: it was never
        # part of the statement in the first place.
        if ln.truncated.lstrip().startswith("!"):
            continue
        yield Finding(
            rule_id="F001",
            severity="critical",
            title="Code silently truncated past column 72",
            detail=(
                "This fixed-form line has non-numeric text beyond column 72. The compiler "
                "discards it without a diagnostic, so the statement being executed is not "
                f"the statement as written. Dropped text: {_snippet(ln.truncated, 40)!r}"
            ),
            path=src.path,
            line=ln.number,
            snippet=_snippet(ln.raw),
            fix="Wrap the statement onto a continuation line, or convert the file to free form.",
            effort_min=10,
        )


@rule
def missing_implicit_none(src: SourceFile) -> Iterator[Finding]:
    """Without IMPLICIT NONE a typo becomes a new variable instead of an error."""
    for unit in src.units:
        if unit.kind == "block data" or unit.implicit_none_in_scope():
            continue
        yield Finding(
            rule_id="F002",
            severity="high",
            title="Program unit has no IMPLICIT NONE",
            detail=(
                f"{unit.kind} '{unit.name}' relies on implicit typing. A misspelled variable "
                "is silently created as a fresh REAL or INTEGER rather than rejected, which is "
                "the single most common source of silent wrong answers in legacy Fortran."
            ),
            path=src.path,
            line=unit.start,
            snippet=_snippet(unit.lines[0].raw if unit.lines else unit.name),
            fix="Add IMPLICIT NONE after the unit header and declare every variable explicitly.",
            effort_min=25,
        )


@rule
def implicit_save_initialisation(src: SourceFile) -> Iterator[Finding]:
    """`integer :: n = 0` in a procedure gives n an implicit SAVE.

    The variable is initialised once at program start, not on each call. Code that
    assumes re-initialisation per call is wrong, and the bug only shows on the
    second call.
    """
    decl = re.compile(
        r"^\s*(integer|real|logical|complex|character|double\s+precision|type\s*\([^)]*\))"
        r"[^:]*::(?P<rest>.*=.*)$",
        re.I,
    )
    proc_ranges = [(u.start, u.end) for u in src.units if u.kind in ("subroutine", "function")]
    for ln in _stmt_lines(src):
        if not any(a <= ln.number <= b for a, b in proc_ranges):
            continue
        m = decl.match(ln.code)
        if not m:
            continue
        rest = m.group("rest")
        if "=>" in rest:  # pointer initialisation, different beast
            continue
        if re.search(r"\bparameter\b", ln.code, re.I):
            continue
        yield Finding(
            rule_id="F003",
            severity="high",
            title="Initialised local has an implicit SAVE",
            detail=(
                "A local variable initialised in its declaration is implicitly SAVEd: it keeps "
                "its value between calls and is set only once, at program start. If this "
                "procedure expects a fresh value on each call, it is silently wrong from the "
                "second call onward."
            ),
            path=src.path,
            line=ln.number,
            snippet=_snippet(ln.raw),
            fix="Declare without an initialiser and assign the value as the first executable statement.",
            effort_min=8,
        )


@rule
def real_equality_comparison(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"(\.eq\.|\.ne\.|==|/=)", re.I)
    # A real literal needs a digit before the point, or a point that is not the
    # closing dot of an operator. Without the lookbehind, `nid.eq.0` yields the
    # "literal" .0 and every integer comparison in the codebase is reported as
    # a dangerous floating-point test - 88% of this rule's output on real code.
    literal = re.compile(
        r"(?:\d+\.\d*|(?<![a-zA-Z.])\.\d+)(?:[ed][-+]?\d+)?", re.I
    )
    for ln in _stmt_lines(src):
        if not pat.search(ln.code):
            continue
        if not literal.search(ln.code):
            continue
        yield Finding(
            rule_id="F004",
            severity="medium",
            title="Exact equality test against a floating-point literal",
            detail=(
                "Comparing a real to a literal with == or .EQ. is only true on exact bit "
                "equality. Rounding, a different optimisation level, or a different compiler "
                "will flip this branch."
            ),
            path=src.path,
            line=ln.number,
            snippet=_snippet(ln.raw),
            fix="Compare against a tolerance: ABS(a - b) <= tol, with tol scaled to the magnitude.",
            effort_min=10,
        )


@rule
def equivalence_statement(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"^\s*equivalence\s*\(", re.I)
    for ln in _stmt_lines(src):
        if pat.match(ln.code):
            yield Finding(
                rule_id="F005",
                severity="high",
                title="EQUIVALENCE aliases two names onto one memory location",
                detail=(
                    "EQUIVALENCE defeats the compiler's aliasing assumptions and blocks "
                    "optimisation and vectorisation. Where the two names have different types "
                    "it is type punning, whose result is not portable between compilers."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Use a derived type, a union via TRANSFER, or simply separate variables.",
                effort_min=30,
            )


@rule
def entry_statement(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"^\s*entry\s+\w+", re.I)
    for ln in _stmt_lines(src):
        if pat.match(ln.code):
            yield Finding(
                rule_id="F006",
                severity="high",
                title="ENTRY statement (obsolescent, deleted in F2018)",
                detail=(
                    "ENTRY creates a second entry point sharing the procedure's local storage. "
                    "It interacts badly with SAVE, is not thread-safe, and modern compilers "
                    "support it only grudgingly."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Split into separate procedures in a module, sharing state via module variables.",
                effort_min=45,
            )


@rule
def hollerith_or_pause(src: SourceFile) -> Iterator[Finding]:
    hollerith = re.compile(r"(?<![\w.])\d+h", re.I)
    pause = re.compile(r"^\s*pause\b", re.I)
    for ln in _stmt_lines(src):
        if pause.match(ln.code):
            yield Finding(
                rule_id="F007",
                severity="high",
                title="PAUSE statement (deleted from the standard)",
                detail="PAUSE was deleted in Fortran 95. It blocks the process waiting on a terminal, which hangs any batch or MPI run.",
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Replace with a WRITE plus, if a stop is genuinely wanted, STOP with an exit code.",
                effort_min=8,
            )
        elif hollerith.search(ln.code) and re.search(r"(format|data|call)\b", ln.code, re.I):
            yield Finding(
                rule_id="F008",
                severity="medium",
                title="Possible Hollerith constant (deleted from the standard)",
                detail="Hollerith nH constants were deleted in Fortran 95 and are supported only as a compiler extension.",
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Replace with a quoted character literal.",
                effort_min=6,
            )


@rule
def arithmetic_if(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"\bif\s*\(.+\)\s*\d+\s*,\s*\d+\s*,\s*\d+\s*$", re.I)
    for ln in _stmt_lines(src):
        if pat.search(ln.code.strip()):
            yield Finding(
                rule_id="F009",
                severity="high",
                title="Arithmetic IF (deleted in F2018)",
                detail=(
                    "The three-branch arithmetic IF dispatches on the sign of an expression. "
                    "It is deleted from the current standard and is notoriously easy to "
                    "misread, especially where the expression is a real that can be exactly zero."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Rewrite as IF / ELSE IF / ELSE on explicit comparisons.",
                effort_min=15,
            )


@rule
def computed_or_assigned_goto(src: SourceFile) -> Iterator[Finding]:
    computed = re.compile(r"\bgo\s*to\s*\(\s*\d+", re.I)
    assigned = re.compile(r"\bassign\s+\d+\s+to\b", re.I)
    for ln in _stmt_lines(src):
        if computed.search(ln.code):
            yield Finding(
                rule_id="F010",
                severity="medium",
                title="Computed GOTO",
                detail="A computed GOTO is an unchecked jump table; an out-of-range index falls through silently rather than erroring.",
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Replace with SELECT CASE, which has a CASE DEFAULT for the out-of-range path.",
                effort_min=20,
            )
        elif assigned.search(ln.code):
            yield Finding(
                rule_id="F011",
                severity="high",
                title="Assigned GOTO (deleted from the standard)",
                detail="ASSIGN and assigned GOTO were deleted in Fortran 95. Control flow becomes impossible to follow statically.",
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Restructure into SELECT CASE or a procedure call.",
                effort_min=35,
            )


# --------------------------------------------------------------------------
# Structural debt: blocks parallelisation, testing and reuse.
# --------------------------------------------------------------------------


@rule
def common_block(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"^\s*common\s*/", re.I)
    bare = re.compile(r"^\s*common\s+[a-z_]", re.I)
    for ln in _stmt_lines(src):
        if pat.match(ln.code) or bare.match(ln.code):
            yield Finding(
                rule_id="F012",
                severity="high",
                title="COMMON block (global mutable state)",
                detail=(
                    "COMMON is untyped global storage. Each program unit re-declares the layout "
                    "by hand, so a mismatch in type or order is undetectable at compile time and "
                    "corrupts memory at run time. It also makes the code impossible to "
                    "thread-parallelise and very hard to unit test."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Move the variables into a MODULE and USE it; the compiler then checks every reference.",
                effort_min=40,
            )


@rule
def nonstandard_type_size(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"\b(real|integer|complex|logical)\s*\*\s*(\d+)", re.I)
    for ln in _stmt_lines(src):
        m = pat.search(ln.code)
        if m:
            yield Finding(
                rule_id="F013",
                severity="medium",
                title=f"Non-standard type size declaration ({m.group(0).strip()})",
                rule_title="Non-standard type size declaration",
                detail=(
                    "The star-size syntax has never been part of any Fortran standard. The "
                    "number means bytes on most compilers but not all, so precision can change "
                    "silently when the code is moved to a different toolchain."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Use KIND with ISO_FORTRAN_ENV, e.g. REAL(real64), and select the kind in one place.",
                effort_min=8,
            )


@rule
def assumed_size_array(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"(dimension\s*\([^)]*\*\s*\)|::[^!]*\([^)]*,\s*\*\s*\)|\w+\s*\(\s*\*\s*\))", re.I)
    decl_kw = re.compile(r"^\s*(real|integer|complex|logical|character|double\s+precision|dimension)\b", re.I)
    for ln in _stmt_lines(src):
        if not decl_kw.match(ln.code):
            continue
        if re.search(r"\bcharacter\b[^)]*\(\s*\*\s*\)", ln.code, re.I):
            continue  # assumed-length character is fine and idiomatic
        if pat.search(ln.code):
            yield Finding(
                rule_id="F014",
                severity="medium",
                title="Assumed-size array dummy argument",
                detail=(
                    "An assumed-size array a(*) carries no extent, so bounds checking cannot "
                    "work and whole-array operations are unavailable. Overruns run past the end "
                    "of the buffer silently."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Use an assumed-shape dummy a(:) with an explicit interface, so extents travel with the array.",
                effort_min=20,
            )


@rule
def missing_intent(src: SourceFile) -> Iterator[Finding]:
    """Report procedures whose dummy arguments carry no INTENT at all."""
    header = re.compile(r"\(([^)]*)\)")
    for unit in src.units:
        if unit.kind not in ("subroutine", "function") or not unit.lines:
            continue
        m = header.search(unit.lines[0].code)
        if not m or not m.group(1).strip():
            continue
        n_args = len([a for a in m.group(1).split(",") if a.strip()])
        body = "\n".join(ln.code for ln in unit.lines[: min(len(unit.lines), 80)])
        if re.search(r"\bintent\s*\(", body, re.I):
            continue
        yield Finding(
            rule_id="F015",
            severity="medium",
            title=f"No INTENT on any of {n_args} dummy arguments",
            rule_title="No INTENT on any dummy argument",
            detail=(
                f"{unit.kind} '{unit.name}' declares no INTENT. The compiler cannot then catch "
                "a write to a value that was meant to be read-only, cannot warn about an OUT "
                "argument left unset, and must assume the worst when optimising."
            ),
            path=src.path,
            line=unit.start,
            snippet=_snippet(unit.lines[0].raw),
            fix="Add INTENT(IN/OUT/INOUT) to every dummy argument and put the procedure in a module.",
            effort_min=15,
        )


@rule
def external_without_interface(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"^\s*external\s+\w", re.I)
    has_interface = any(re.match(r"^\s*interface\b", ln.code, re.I) for ln in src.lines)
    for ln in _stmt_lines(src):
        if pat.match(ln.code) and not has_interface:
            yield Finding(
                rule_id="F016",
                severity="medium",
                title="EXTERNAL procedure with no explicit interface",
                detail=(
                    "With only EXTERNAL, the compiler cannot check argument types, counts or "
                    "intents at the call site. Mismatches become memory corruption at run time."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Declare the procedure in a module, or provide an INTERFACE block.",
                effort_min=20,
            )


@rule
def shared_do_termination(src: SourceFile) -> Iterator[Finding]:
    """DO loops terminating on a shared label, or on anything but CONTINUE/END DO."""
    pat = re.compile(r"^\s*do\s+(\d+)\s*[, ]", re.I)
    seen = {}
    for ln in _stmt_lines(src):
        m = pat.match(ln.code)
        if not m:
            continue
        label = m.group(1)
        if label in seen:
            yield Finding(
                rule_id="F017",
                severity="medium",
                title=f"Two DO loops share terminating label {label}",
                rule_title="Two DO loops share a terminating label",
                detail=(
                    f"A shared loop termination label (also used at line {seen[label]}) was "
                    "deleted from the standard in Fortran 2018 and is a classic source of "
                    "off-by-one nesting mistakes during any rewrite."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Give each loop its own END DO.",
                effort_min=15,
            )
        else:
            seen[label] = ln.number


@rule
def fixed_form_source(src: SourceFile) -> Iterator[Finding]:
    """One finding per file, not per line: this is a whole-file property."""
    if src.form != "fixed" or not src.lines:
        return
    yield Finding(
        rule_id="F018",
        severity="low",
        title="Fixed-form source",
        detail=(
            "This file uses the punched-card layout: column-sensitive, a 72-column limit, and "
            "no free use of whitespace. Every modern tool, formatter and language server works "
            "better on free form."
        ),
        path=src.path,
        line=1,
        # No path here: the location line above already carries it, and the
        # snippet is rendered before paths are made relative for the report.
        snippet=f"{src.loc} lines of fixed-form source, {len(src.units)} program units",
        fix="Convert to free form (.f90) as a mechanical first step before any semantic change.",
        effort_min=max(10, src.loc // 40),
    )


@rule
def goto_density(src: SourceFile) -> Iterator[Finding]:
    """Plain GOTOs are reported per unit, so a spaghetti procedure surfaces once, loudly."""
    plain = re.compile(r"\bgo\s*to\s+\d+", re.I)
    for unit in src.units:
        hits = [ln for ln in unit.lines if plain.search(ln.code)]
        if len(hits) < 3:
            continue
        yield Finding(
            rule_id="F019",
            severity="medium",
            title=f"{len(hits)} unstructured GOTOs in one procedure",
            rule_title="Dense unstructured GOTO in one procedure",
            detail=(
                f"{unit.kind} '{unit.name}' contains {len(hits)} GOTO statements over "
                f"{unit.length} lines. Dense jump-based control flow is the main reason legacy "
                "numerical code cannot be safely refactored or parallelised."
            ),
            path=src.path,
            line=hits[0].number,
            snippet=_snippet(hits[0].raw),
            fix="Restructure into DO / EXIT / CYCLE and IF blocks, one loop at a time, with a regression test at each step.",
            effort_min=20 * len(hits),
        )


_DATA_LINE = re.compile(r"^\s*(data\s|\w+\s*\([^)]*\)\s*=)", re.I)


def _is_data_table(unit) -> bool:
    """True when a procedure body is overwhelmingly DATA / array assignments."""
    body = [ln for ln in unit.lines if not ln.is_comment and not ln.blank]
    if len(body) < 50:
        return False
    hits = sum(1 for ln in body if _DATA_LINE.match(ln.code))
    return hits / len(body) >= 0.8


@rule
def oversized_procedure(src: SourceFile) -> Iterator[Finding]:
    for unit in src.units:
        if unit.kind not in ("subroutine", "function", "program"):
            continue
        # An unterminated unit was stretched to end-of-file by the parser's
        # fallback, so its length is an artifact. Reporting it produced a
        # "Procedure is 32,411 lines long" finding on a real codebase.
        if not unit.terminated:
            continue
        if unit.length < 300:
            continue
        # A generated lookup table is not a refactoring candidate. MOPAC has a
        # 32,411-line subroutine that is 99.9% DATA statements; reporting it as
        # "too large to unit test" is true and useless. Judge the construct in
        # context, not by line count alone.
        if _is_data_table(unit):
            continue
        yield Finding(
            rule_id="F020",
            severity="medium",
            title=f"Procedure is {unit.length} lines long",
            rule_title="Procedure too large to unit test",
            detail=(
                f"{unit.kind} '{unit.name}' spans {unit.length} lines. Procedures this large "
                "cannot be unit tested in isolation, which is what makes a modernisation "
                "project risky: there is no way to prove the rewrite matches the original."
            ),
            path=src.path,
            line=unit.start,
            snippet=_snippet(unit.lines[0].raw if unit.lines else unit.name),
            fix="Extract the inner computational kernels into separate, testable module procedures.",
            effort_min=90,
        )


@rule
def implicit_typing_statement(src: SourceFile) -> Iterator[Finding]:
    pat = re.compile(r"^\s*implicit\s+(?!none\b)", re.I)
    for ln in _stmt_lines(src):
        if pat.match(ln.code):
            yield Finding(
                rule_id="F021",
                severity="high",
                title="Explicit IMPLICIT typing rule",
                detail=(
                    "An IMPLICIT statement other than IMPLICIT NONE actively maps undeclared "
                    "names to a type. This hides typos and, where the rule sets a non-default "
                    "precision, changes numerical results in a way that is invisible at the "
                    "point of use."
                ),
                path=src.path,
                line=ln.number,
                snippet=_snippet(ln.raw),
                fix="Delete the statement, add IMPLICIT NONE, and declare the affected variables.",
                effort_min=25,
            )


@rule
def unterminated_program_unit(src: SourceFile) -> Iterator[Finding]:
    """The parser never found this unit's END statement.

    Everything after the unit header is then attributed to it, so any analysis
    of the rest of the file is unreliable. Worth surfacing rather than hiding:
    it usually means an unusual construct, a preprocessor branch, or a source
    form this tool has read wrongly.
    """
    for unit in src.units:
        if unit.terminated or not unit.lines:
            continue
        yield Finding(
            rule_id="F022",
            severity="medium",
            title="Could not find the end of this program unit",
            rule_title="Program unit end not found",
            detail=(
                f"No END statement was matched for {unit.kind} '{unit.name}', so the "
                f"parser attributed everything to the end of the file to it. Findings "
                f"reported for this file after line {unit.start} may be unreliable."
            ),
            path=src.path,
            line=unit.start,
            snippet=_snippet(unit.lines[0].raw),
            fix="Check for an unusual END form, a preprocessor branch, or a misread source form.",
            effort_min=10,
        )


def run_rules(src: SourceFile) -> List[Finding]:
    out: List[Finding] = []
    for fn in _RULES:
        out.extend(fn(src))
    return out
