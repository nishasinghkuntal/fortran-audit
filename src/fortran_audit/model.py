"""Core data structures shared by the parser, the rules, and the reporters."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import List, Optional

SEVERITIES = ("critical", "high", "medium", "low")

# How much a single finding of each severity contributes to the risk score.
SEVERITY_WEIGHT = {"critical": 10.0, "high": 5.0, "medium": 2.0, "low": 0.5}

# Smallest codebase size used when normalising the score, so that tiny files
# cannot reach an alarming score on one or two findings.
_SCORE_FLOOR_LOC = 200


@dataclass
class Line:
    """One physical source line, pre-chewed so rules never re-do lexing."""

    number: int
    raw: str
    code: str  # comments and string literals blanked out; original case kept
    is_comment: bool = False
    is_continuation: bool = False
    label: Optional[str] = None  # leading statement label, e.g. "100"
    truncated: str = ""  # fixed-form text past column 72 that the compiler drops

    @property
    def lower(self) -> str:
        return self.code.lower()

    @property
    def blank(self) -> bool:
        return not self.code.strip()


@dataclass
class Unit:
    """A program unit or procedure: program, subroutine, function, module, block data."""

    kind: str
    name: str
    start: int
    end: int
    lines: List[Line] = field(default_factory=list)
    has_implicit_none: bool = False
    has_contains: bool = False
    # False when the unit was closed by the end-of-file fallback rather than a
    # real END statement. Its `end` (and therefore `length`) is then an
    # artifact, not a measurement.
    terminated: bool = False
    # The enclosing program unit, for procedures that appear after CONTAINS.
    parent: Optional["Unit"] = field(default=None, repr=False, compare=False)

    @property
    def length(self) -> int:
        return self.end - self.start + 1

    def implicit_none_in_scope(self) -> bool:
        """True if this unit or any host of it declares IMPLICIT NONE.

        A contained procedure inherits the host's implicit typing rules, so a
        module with IMPLICIT NONE covers every procedure after its CONTAINS.
        """
        unit = self
        seen = set()
        while unit is not None and id(unit) not in seen:
            if unit.has_implicit_none:
                return True
            seen.add(id(unit))
            unit = unit.parent
        return False


@dataclass
class SourceFile:
    path: str
    form: str  # "fixed" or "free"
    lines: List[Line] = field(default_factory=list)
    units: List[Unit] = field(default_factory=list)
    read_error: Optional[str] = None

    @property
    def loc(self) -> int:
        """Lines of actual code, excluding blanks and comments."""
        return sum(1 for ln in self.lines if not ln.is_comment and not ln.blank)


@dataclass
class Finding:
    rule_id: str
    severity: str
    title: str
    detail: str
    path: str
    line: int
    snippet: str
    fix: str
    effort_min: int = 5  # rough minutes to remediate this one occurrence
    # A stable label for the summary table. `title` may embed specifics such as
    # a line count, which would otherwise give every finding its own table row.
    rule_title: str = ""

    @property
    def group_title(self) -> str:
        return self.rule_title or self.title

    def stable_id(self, occurrence: int = 0) -> str:
        """An identity that survives edits elsewhere in the file.

        Deliberately excludes the line number: inserting a line above a finding
        must not make it look like the old one disappeared and a new one
        appeared. Whitespace in the snippet is normalised so reformatting does
        not change it either. `occurrence` separates genuinely identical lines
        within one file.
        """
        basis = "|".join([
            self.rule_id,
            self.path,
            " ".join(self.snippet.split()),
            str(occurrence),
        ])
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:12]

    def sort_key(self):
        return (SEVERITIES.index(self.severity), self.path, self.line)


@dataclass
class AuditResult:
    files: List[SourceFile] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)

    @property
    def total_loc(self) -> int:
        return sum(f.loc for f in self.files)

    @property
    def total_units(self) -> int:
        return sum(len(f.units) for f in self.files)

    @property
    def effort_hours(self) -> float:
        return sum(f.effort_min for f in self.findings) / 60.0

    def counts_by_severity(self) -> dict:
        out = {s: 0 for s in SEVERITIES}
        for f in self.findings:
            out[f.severity] += 1
        return out

    def counts_by_rule(self) -> dict:
        out = {}
        for f in self.findings:
            key = (f.rule_id, f.group_title, f.severity)
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    def risk_score(self) -> int:
        """0 (clean) to 100 (alarming), normalised per 1000 lines of code."""
        if self.total_loc == 0:
            return 0
        weighted = sum(SEVERITY_WEIGHT[f.severity] for f in self.findings)
        # Floor the denominator: without it a 20-line file with one finding
        # divides by 0.02 kLOC and pins the score at 100 for no good reason.
        kloc = max(self.total_loc, _SCORE_FLOOR_LOC) / 1000.0
        per_kloc = weighted / kloc
        # 200 weighted points per kLOC is treated as the practical ceiling.
        return max(0, min(100, round(per_kloc / 2.0)))

    def grade(self) -> str:
        s = self.risk_score()
        if s < 10:
            return "A"
        if s < 25:
            return "B"
        if s < 45:
            return "C"
        if s < 70:
            return "D"
        return "F"
