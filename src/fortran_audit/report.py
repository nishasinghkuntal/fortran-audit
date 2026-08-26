"""Terminal reporting."""

from __future__ import annotations

import os
import sys
from typing import List

from .model import AuditResult, Finding

_COLORS = {
    "critical": "\033[1;97;41m",
    "high": "\033[1;31m",
    "medium": "\033[1;33m",
    "low": "\033[1;36m",
    "dim": "\033[2m",
    "bold": "\033[1m",
    "green": "\033[1;32m",
    "reset": "\033[0m",
}


def _supports_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


class Painter:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, key: str, text: str) -> str:
        if not self.enabled:
            return text
        return f"{_COLORS.get(key, '')}{text}{_COLORS['reset']}"


def _bar(count: int, total: int, width: int = 28) -> str:
    if total <= 0:
        return " " * width
    filled = int(round(width * count / total))
    return "█" * filled + "·" * (width - filled)


def print_report(result: AuditResult, root: str, top: int, color: bool = None) -> None:
    paint = Painter(_supports_color() if color is None else color)
    counts = result.counts_by_severity()
    total = len(result.findings)

    print()
    print(paint("bold", "  fortran-audit") + paint("dim", f"  ·  {root}"))
    print(paint("dim", "  " + "─" * 68))

    n_files = len(result.files)
    fixed = sum(1 for f in result.files if f.form == "fixed")
    print(
        f"  {n_files} file{'s' if n_files != 1 else ''} · {result.total_loc:,} lines of code · "
        f"{result.total_units} program units · {fixed} fixed-form"
    )
    print()

    grade = result.grade()
    grade_key = {"A": "green", "B": "green", "C": "medium", "D": "high", "F": "critical"}[grade]
    print(
        f"  Modernisation risk  {paint(grade_key, f' {grade} ')}  "
        f"score {result.risk_score()}/100    "
        f"estimated remediation {paint('bold', f'{result.effort_hours:,.0f} hours')}"
    )
    print()

    for sev in ("critical", "high", "medium", "low"):
        c = counts[sev]
        if c == 0:
            continue
        print(f"  {paint(sev, f'{sev:>8}')}  {c:>5}  {paint('dim', _bar(c, total))}")
    print()

    if not result.findings:
        print(paint("green", "  No findings. This codebase is in good shape."))
        print()
        return

    print(paint("bold", "  Findings by rule"))
    print(paint("dim", "  " + "─" * 68))
    for (rule_id, title, sev), n in list(result.counts_by_rule().items()):
        print(f"  {paint('dim', rule_id)}  {paint(sev, f'{sev:>8}')}  {n:>5}×  {title}")
    print()

    shown: List[Finding] = sorted(result.findings, key=lambda f: f.sort_key())[:top]
    print(paint("bold", f"  Top {len(shown)} findings"))
    print(paint("dim", "  " + "─" * 68))
    for f in shown:
        loc = f"{f.path}:{f.line}"
        print(f"  {paint(f.severity, f' {f.severity.upper()} ')} {paint('bold', f.title)}")
        print(f"    {paint('dim', loc)}")
        print(f"    {paint('dim', '│')} {f.snippet}")
        print(f"    → {f.fix}")
        print()

    if total > len(shown):
        print(paint("dim", f"  … and {total - len(shown)} more. Use --html for the full report."))
        print()
