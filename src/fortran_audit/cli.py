"""Command line entry point."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
from pathlib import Path

from . import __version__
from .html_report import build_html
from .model import AuditResult
from .parser import collect_sources, parse_file
from .report import print_report
from .rules import run_rules

SEV_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _findings_json(result):
    """Serialise findings, each with an id that is stable across runs.

    Identical lines within one file are separated by an occurrence counter, so
    every finding in a run has a distinct id even when the source repeats.
    """
    seen = {}
    out = []
    for f in sorted(result.findings, key=lambda f: f.sort_key()):
        key = (f.rule_id, f.path, " ".join(f.snippet.split()))
        n = seen.get(key, 0)
        seen[key] = n + 1
        out.append({
            "id": f.stable_id(n),
            "rule": f.rule_id, "severity": f.severity, "title": f.title,
            "path": f.path, "line": f.line, "snippet": f.snippet,
            "detail": f.detail, "fix": f.fix, "effort_min": f.effort_min,
        })
    return out


def form_for(path: Path, fixed_globs, free_globs):
    """Decide whether the user has declared this file's source form.

    Later patterns win, so a broad rule can be narrowed by a specific one:
        --fixed-form 'src/*.F' --free-form 'src/modern/*.F'
    Patterns match the path as given, its resolved form, and its bare name, so
    both 'src/legacy/*.f' and '*.f' do what a reader expects.
    """
    chosen = None
    candidates = [str(path), str(path.resolve()), path.name]
    for glob in fixed_globs:
        if any(fnmatch.fnmatch(c, glob) for c in candidates):
            chosen = "fixed"
    for glob in free_globs:
        if any(fnmatch.fnmatch(c, glob) for c in candidates):
            chosen = "free"
    return chosen


def relativise(result, targets) -> str:
    """Rewrite absolute paths as paths relative to what was scanned.

    A report is a deliverable that gets emailed to someone else. Leaking the
    scanning machine's directory layout into it looks careless and tells the
    reader nothing. Returns a short label for the scan root.
    """
    resolved = [Path(t).resolve() for t in targets]
    if len(resolved) == 1:
        base = resolved[0] if resolved[0].is_dir() else resolved[0].parent
    else:
        try:
            base = Path(os.path.commonpath([str(r) for r in resolved]))
        except ValueError:
            return targets[0] if len(targets) == 1 else f"{len(targets)} targets"

    def rel(value: str) -> str:
        try:
            return str(Path(value).resolve().relative_to(base))
        except (ValueError, OSError):
            return value

    for src in result.files:
        src.path = rel(src.path)
    for finding in result.findings:
        finding.path = rel(finding.path)
    return base.name or str(base)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fortran-audit",
        description="Audit legacy Fortran for latent bugs, dead standards and portability hazards.",
        epilog="Example: fortran-audit ./src --html report.html --min-severity high",
    )
    p.add_argument("paths", nargs="*", default=["."], help="files or directories to scan")
    p.add_argument("--html", metavar="FILE", help="write a self-contained HTML report")
    p.add_argument("--json", metavar="FILE", help="write findings as JSON")
    p.add_argument(
        "--min-severity",
        choices=("low", "medium", "high", "critical"),
        default="low",
        help="hide findings below this severity (default: low)",
    )
    p.add_argument("--top", type=int, default=12, help="findings to print in the terminal (default: 12)")
    p.add_argument("--exclude", action="append", default=[], metavar="SUBSTR",
                   help="skip paths containing this substring; repeatable")
    p.add_argument("--fixed-form", action="append", default=[], metavar="GLOB",
                   help="treat matching files as fixed form instead of guessing; repeatable")
    p.add_argument("--free-form", action="append", default=[], metavar="GLOB",
                   help="treat matching files as free form instead of guessing; repeatable")
    p.add_argument("--fail-on", choices=("never", "low", "medium", "high", "critical"),
                   default="never", help="exit non-zero if any finding reaches this severity")
    p.add_argument("--quiet", action="store_true", help="suppress the terminal report")
    p.add_argument("--version", action="version", version=f"fortran-audit {__version__}")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    paths = args.paths or ["."]

    for target in paths:
        if not Path(target).exists():
            print(f"fortran-audit: no such file or directory: {target}", file=sys.stderr)
            return 2

    sources = collect_sources(paths, args.exclude)
    if not sources:
        print(
            "fortran-audit: no Fortran source files found "
            "(looking for .f .for .f77 .ftn .fpp .f90 .f95 .f03 .f08 .f18)",
            file=sys.stderr,
        )
        return 2

    result = AuditResult()
    floor = SEV_RANK[args.min_severity]
    for path in sources:
        src = parse_file(path, form_for(path, args.fixed_form, args.free_form))
        if src.read_error:
            print(f"fortran-audit: skipping {path}: {src.read_error}", file=sys.stderr)
            continue
        result.files.append(src)
        for finding in run_rules(src):
            if SEV_RANK[finding.severity] >= floor:
                result.findings.append(finding)

    root = relativise(result, paths)

    if not args.quiet:
        print_report(result, root, args.top)

    if args.html:
        Path(args.html).write_text(build_html(result, root), encoding="utf-8")
        print(f"  HTML report written to {args.html}")

    if args.json:
        payload = {
            "version": __version__,
            "root": root,
            "summary": {
                "files": len(result.files),
                "loc": result.total_loc,
                "program_units": result.total_units,
                "findings": len(result.findings),
                "risk_score": result.risk_score(),
                "grade": result.grade(),
                "effort_hours": round(result.effort_hours, 1),
                "by_severity": result.counts_by_severity(),
            },
            "findings": _findings_json(result),
        }
        Path(args.json).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"  JSON report written to {args.json}")

    if args.fail_on != "never":
        threshold = SEV_RANK[args.fail_on]
        if any(SEV_RANK[f.severity] >= threshold for f in result.findings):
            return 1
    return 0
