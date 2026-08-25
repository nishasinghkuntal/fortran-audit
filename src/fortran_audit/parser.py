"""A pragmatic Fortran lexer.

This is deliberately not a full parser. Rules need three things and nothing more:
line-level code with comments and string literals blanked out, the source form,
and the boundaries of each program unit. Getting those three right on real
FORTRAN 77 in the wild is most of the battle.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from .model import Line, SourceFile, Unit

FIXED_SUFFIXES = {".f", ".for", ".f77", ".ftn", ".fpp"}
FREE_SUFFIXES = {".f90", ".f95", ".f03", ".f08", ".f18"}
SOURCE_SUFFIXES = FIXED_SUFFIXES | FREE_SUFFIXES

# Fixed-form comment markers, only meaningful in column 1.
_FIXED_COMMENT = set("cC*dD!")

_TYPE_PREFIX = r"(?:(?:real|integer|complex|logical|character|double\s+precision|double\s+complex|type)\s*(?:\*\s*\d+)?(?:\s*\([^)]*\))?\s+)?"
_PROC_ATTRS = r"(?:(?:recursive|pure|impure|elemental|module)\s+)*"

RE_PROGRAM = re.compile(r"^\s*program\s+(\w+)", re.I)
RE_MODULE = re.compile(r"^\s*module\s+(?!procedure\b)(\w+)", re.I)
RE_SUBMODULE = re.compile(r"^\s*submodule\s*\(", re.I)
RE_BLOCKDATA = re.compile(r"^\s*block\s*data(?:\s+(\w+))?", re.I)
RE_SUBROUTINE = re.compile(r"^\s*" + _PROC_ATTRS + r"subroutine\s+(\w+)", re.I)
RE_FUNCTION = re.compile(
    r"^\s*" + _PROC_ATTRS + _TYPE_PREFIX + _PROC_ATTRS + r"function\s+(\w+)\s*\(", re.I
)
RE_END = re.compile(
    r"^\s*end\s*(program|module|submodule|subroutine|function|block\s*data)?\s*(\w+)?\s*$", re.I
)
RE_CONTAINS = re.compile(r"^\s*contains\s*$", re.I)
RE_IMPLICIT_NONE = re.compile(r"^\s*implicit\s+none\b", re.I)
RE_LABEL = re.compile(r"^\s*(\d+)\s")

# Statements that look like `end` but are not a unit terminator.
RE_END_CONSTRUCT = re.compile(
    r"^\s*end\s*(if|do|select|where|forall|associate|type|interface|block|enum|critical|team)\b",
    re.I,
)


def detect_form(path: Path, text: str) -> str:
    """Decide fixed vs free form from the extension, then from the text itself."""
    suffix = path.suffix.lower()
    if suffix in FREE_SUFFIXES:
        return "free"
    if suffix in FIXED_SUFFIXES:
        return "fixed"

    # Unknown extension: look for the two unmistakable fixed-form tells.
    for raw in text.splitlines()[:400]:
        if raw[:1] in _FIXED_COMMENT and raw[:1] not in "!":
            return "fixed"
        if len(raw) > 5 and raw[:5].strip() == "" and raw[5:6] not in ("", " ", "0"):
            return "fixed"
    return "free"


def _blank_strings(code: str) -> str:
    """Replace the contents of string literals with spaces, keeping the quotes.

    Keeping length identical means column numbers stay meaningful, and rules that
    grep for keywords never match text inside a message string.
    """
    out = []
    quote: Optional[str] = None
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if quote is None:
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
            else:
                out.append(ch)
        else:
            if ch == quote:
                # A doubled quote is an escaped quote inside the literal.
                if i + 1 < n and code[i + 1] == quote:
                    out.append(" ")
                    out.append(" ")
                    i += 2
                    continue
                quote = None
                out.append(ch)
            else:
                out.append(" ")
        i += 1
    return "".join(out)


def _strip_free_comment(code: str) -> str:
    """Drop a trailing `!` comment. Assumes literals are already blanked."""
    idx = code.find("!")
    return code if idx < 0 else code[:idx]


def parse_fixed(raw_lines: List[str]) -> List[Line]:
    lines: List[Line] = []
    for i, raw in enumerate(raw_lines, start=1):
        stripped = raw.rstrip("\n")
        first = stripped[:1]

        if not stripped.strip():
            lines.append(Line(i, stripped, "", is_comment=False))
            continue

        if first in _FIXED_COMMENT:
            lines.append(Line(i, stripped, "", is_comment=True))
            continue

        # Columns 73+ are not part of the statement in fixed form.
        body = stripped[:72]
        truncated = stripped[72:].rstrip()

        cont = len(body) > 5 and body[5] not in ("", " ", "0")
        label_txt = body[:5].strip()
        label = label_txt if label_txt.isdigit() else None

        # Column 1-5 is the label field, column 6 is continuation, code starts at 7.
        stmt = (" " * 6 + body[6:]) if len(body) > 6 else ""
        stmt = _blank_strings(stmt)
        stmt = _strip_free_comment(stmt)  # `!` is a comment in fixed form too, per F90
        lines.append(
            Line(i, stripped, stmt, is_continuation=cont, label=label, truncated=truncated)
        )
    return lines


def parse_free(raw_lines: List[str]) -> List[Line]:
    lines: List[Line] = []
    prev_continues = False
    for i, raw in enumerate(raw_lines, start=1):
        stripped = raw.rstrip("\n")
        lead = stripped.lstrip()

        if not lead:
            lines.append(Line(i, stripped, ""))
            prev_continues = False
            continue

        if lead.startswith("!"):
            lines.append(Line(i, stripped, "", is_comment=True))
            continue  # a comment does not break a continuation chain

        code = _strip_free_comment(_blank_strings(stripped))
        is_cont = prev_continues or lead.startswith("&")

        m = RE_LABEL.match(code)
        label = m.group(1) if m else None

        prev_continues = code.rstrip().endswith("&")
        lines.append(Line(i, stripped, code, is_continuation=is_cont, label=label))
    return lines


def _unit_start(code: str):
    """Return (kind, name) if this line opens a program unit, else None."""
    for regex, kind in (
        (RE_PROGRAM, "program"),
        (RE_MODULE, "module"),
        (RE_BLOCKDATA, "block data"),
        (RE_SUBROUTINE, "subroutine"),
        (RE_FUNCTION, "function"),
    ):
        m = regex.match(code)
        if m:
            name = (m.group(1) if m.lastindex else None) or "<unnamed>"
            return kind, name
    if RE_SUBMODULE.match(code):
        return "submodule", "<submodule>"
    return None


def find_units(lines: List[Line]) -> List[Unit]:
    """Walk the file and bracket each program unit.

    Nested procedures after CONTAINS are recorded as their own units; a stack keeps
    the enclosing host unit's boundaries correct.
    """
    units: List[Unit] = []
    stack: List[Unit] = []

    for ln in lines:
        if ln.is_comment or ln.blank or ln.is_continuation:
            continue
        code = ln.code.strip()
        if not code:
            continue

        if RE_END_CONSTRUCT.match(code):
            continue

        started = _unit_start(code)
        if started:
            kind, name = started
            unit = Unit(
                kind=kind,
                name=name,
                start=ln.number,
                end=ln.number,
                parent=stack[-1] if stack else None,
            )
            stack.append(unit)
            units.append(unit)
            continue

        if not stack:
            continue
        current = stack[-1]

        if RE_IMPLICIT_NONE.match(code):
            current.has_implicit_none = True
            continue
        if RE_CONTAINS.match(code):
            current.has_contains = True
            continue

        if RE_END.match(code):
            current.end = ln.number
            stack.pop()

    # Anything left unterminated runs to the end of the file.
    if lines:
        last = lines[-1].number
        for unit in stack:
            unit.end = last

    # Attach the lines belonging to each unit, excluding lines owned by a nested unit.
    by_number = {ln.number: ln for ln in lines}
    for unit in units:
        inner = [
            u for u in units if u is not unit and u.start > unit.start and u.end <= unit.end
        ]
        blocked = set()
        for u in inner:
            blocked.update(range(u.start, u.end + 1))
        unit.lines = [
            by_number[n]
            for n in range(unit.start, unit.end + 1)
            if n in by_number and n not in blocked
        ]
    return units


def parse_file(path: Path) -> SourceFile:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return SourceFile(path=str(path), form="free", read_error=str(exc))

    form = detect_form(path, text)
    raw_lines = text.splitlines()
    lines = parse_fixed(raw_lines) if form == "fixed" else parse_free(raw_lines)
    units = find_units(lines)
    return SourceFile(path=str(path), form=form, lines=lines, units=units)


def collect_sources(targets: List[str], exclude: List[str]) -> List[Path]:
    """Expand files and directories into a sorted, de-duplicated list of sources."""
    found: List[Path] = []
    seen = set()
    for target in targets:
        p = Path(target)
        candidates = (
            [p]
            if p.is_file()
            else sorted(q for q in p.rglob("*") if q.suffix.lower() in SOURCE_SUFFIXES)
        )
        for c in candidates:
            if c.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            resolved = c.resolve()
            if resolved in seen:
                continue
            if any(pat in str(c) for pat in exclude):
                continue
            seen.add(resolved)
            found.append(c)
    return found
