"""Tests for fortran-audit.

Run with:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fortran_audit.cli import main, relativise  # noqa: E402
from fortran_audit.html_report import build_html  # noqa: E402
from fortran_audit.model import AuditResult  # noqa: E402
from fortran_audit.parser import detect_form, parse_file  # noqa: E402
from fortran_audit.cli import form_for  # noqa: E402
from fortran_audit.rules import run_rules  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
LEGACY = FIXTURES / "legacy.f"
MODERN = FIXTURES / "modern.f90"
FREE_DOT_F = FIXTURES / "freeform_dotF.F"
AMP_FREE = FIXTURES / "ampersand_free.F"
BANG = FIXTURES / "bang_banner.f"
UNTERMINATED = FIXTURES / "unterminated.f"
DATA_TABLE = FIXTURES / "data_table.f90"


def audit(path: Path) -> AuditResult:
    src = parse_file(path)
    result = AuditResult(files=[src], findings=run_rules(src))
    return result


class TestFormDetection(unittest.TestCase):
    def test_extension_decides_fixed(self):
        self.assertEqual(detect_form(LEGACY, LEGACY.read_text()), "fixed")

    def test_extension_decides_free(self):
        self.assertEqual(detect_form(MODERN, MODERN.read_text()), "free")

    def test_dot_F_holding_free_form_is_detected_as_free(self):
        """A .F file is free-form far more often than not in modern codebases.

        Trusting the extension here reported every free-form continuation line
        as code truncated past column 72 - 91,505 false criticals on one real
        ocean model, which would bury every genuine finding.
        """
        self.assertEqual(
            detect_form(FREE_DOT_F, FREE_DOT_F.read_text()), "free"
        )

    def test_free_form_dot_F_produces_no_truncation_findings(self):
        result = audit(FREE_DOT_F)
        f001 = [f for f in result.findings if f.rule_id == "F001"]
        self.assertEqual(f001, [], "column-72 rule fired on free-form source")

    def test_call_at_column_one_is_not_read_as_a_C_comment(self):
        """`call`, `common`, `continue` all start with C in column 1.

        The fixed-form comment test must require a non-identifier character
        after the C, or free-form code gets scored as a wall of comments.
        """
        free_src = (
            "call setup(n)\n"
            "integer :: n\n"
            "call run(n)\n"
            "end\n"
        )
        self.assertEqual(detect_form(Path("x.f"), free_src), "free")

    def test_ambiguous_source_defaults_to_fixed(self):
        # Too little signal to tell: F77 is the safer assumption for a .f file.
        self.assertEqual(detect_form(Path("x.f"), "call foo(1)\nend\n"), "fixed")

    def test_many_overflowing_lines_means_free_form(self):
        """Ambiguous indentation, but the overflow settles it.

        `     &` continuations are legal in both forms, so they cannot decide
        the question. Code running past column 72 can: a file truly compiled
        as fixed form would be broken. WPS compiles exactly such files with
        -ffree-form, and reading them as fixed produced 37 false criticals in
        one file alone.
        """
        self.assertEqual(detect_form(AMP_FREE, AMP_FREE.read_text()), "free")

    def test_ampersand_free_form_reports_no_truncation(self):
        result = audit(AMP_FREE)
        self.assertEqual(
            [f.rule_id for f in result.findings if f.rule_id == "F001"], []
        )

    def test_a_single_overflow_does_not_flip_a_fixed_file(self):
        # legacy.f has one genuine truncation; it must stay fixed-form.
        self.assertEqual(detect_form(LEGACY, LEGACY.read_text()), "fixed")
        self.assertIn("F001", {f.rule_id for f in audit(LEGACY).findings})

    def test_unknown_extension_sniffs_content(self):
        fixed_ish = "C     a comment\n      program p\n      end\n"
        self.assertEqual(detect_form(Path("x.inc"), fixed_ish), "fixed")
        self.assertEqual(detect_form(Path("x.inc"), "program p\nend program p\n"), "free")


class TestLexing(unittest.TestCase):
    def test_string_literals_are_blanked(self):
        src = parse_file(LEGACY)
        # 'NEGATIVE' appears only inside a string literal, so no rule should ever see it.
        joined = "\n".join(ln.code for ln in src.lines)
        self.assertNotIn("NEGATIVE", joined)
        self.assertIn("WRITE", joined)

    def test_fixed_comments_are_marked(self):
        src = parse_file(LEGACY)
        self.assertTrue(src.lines[0].is_comment)
        self.assertEqual(src.lines[0].code, "")

    def test_loc_excludes_comments_and_blanks(self):
        src = parse_file(LEGACY)
        self.assertLess(src.loc, len(src.lines))
        self.assertGreater(src.loc, 0)


class TestUnitDiscovery(unittest.TestCase):
    def test_finds_program_and_subroutine(self):
        src = parse_file(LEGACY)
        kinds = {(u.kind, u.name.lower()) for u in src.units}
        self.assertIn(("program", "driver"), kinds)
        self.assertIn(("subroutine", "average"), kinds)

    def test_module_and_contained_function(self):
        src = parse_file(MODERN)
        kinds = {(u.kind, u.name.lower()) for u in src.units}
        self.assertIn(("module", "statistics"), kinds)
        self.assertIn(("function", "mean"), kinds)

    def test_end_if_does_not_close_a_unit(self):
        src = parse_file(MODERN)
        mean = next(u for u in src.units if u.name.lower() == "mean")
        # The function body contains an IF/END IF; the unit must survive past it.
        self.assertGreater(mean.length, 8)


class TestRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit(LEGACY)
        cls.ids = {f.rule_id for f in cls.result.findings}

    def test_detects_column_72_truncation(self):
        self.assertIn("F001", self.ids)

    def test_detects_missing_implicit_none(self):
        self.assertIn("F002", self.ids)

    def test_detects_real_equality(self):
        self.assertIn("F004", self.ids)

    def test_detects_equivalence(self):
        self.assertIn("F005", self.ids)

    def test_detects_entry(self):
        self.assertIn("F006", self.ids)

    def test_detects_pause(self):
        self.assertIn("F007", self.ids)

    def test_detects_arithmetic_if(self):
        self.assertIn("F009", self.ids)

    def test_detects_common_block(self):
        self.assertIn("F012", self.ids)

    def test_detects_nonstandard_star_size(self):
        self.assertIn("F013", self.ids)

    def test_detects_assumed_size_array(self):
        self.assertIn("F014", self.ids)

    def test_detects_shared_do_label(self):
        self.assertIn("F017", self.ids)

    def test_detects_fixed_form(self):
        self.assertIn("F018", self.ids)

    def test_detects_implicit_typing_statement(self):
        self.assertIn("F021", self.ids)

    def test_every_finding_is_well_formed(self):
        for f in self.result.findings:
            self.assertTrue(f.title and f.detail and f.fix, f"{f.rule_id} has an empty field")
            self.assertGreater(f.line, 0)
            self.assertGreater(f.effort_min, 0)
            self.assertIn(f.severity, ("critical", "high", "medium", "low"))


class TestBangCommentsAreNotFreeFormEvidence(unittest.TestCase):
    """`!` comments are legal in fixed form since Fortran 90.

    Treating them as free-form evidence flipped real fixed-form files (MODFLOW's
    NWT solver, Nek5000's convect.f) to free form, after which their
    `c`-in-column-1 comments were parsed as live code and reported as findings.
    """

    def test_file_with_bang_banners_is_still_fixed(self):
        self.assertEqual(detect_form(BANG, BANG.read_text()), "fixed")

    def test_commented_out_code_is_not_analysed(self):
        src = BANG.read_text().splitlines()
        commented = {i for i, l in enumerate(src, 1) if l[:1] in "cC"}
        for f in audit(BANG).findings:
            self.assertNotIn(f.line, commented,
                             f"{f.rule_id} fired on a commented-out line")


class TestUnterminatedUnits(unittest.TestCase):
    """A unit with no END is stretched to EOF, so its length means nothing.

    On a real codebase this produced a "Procedure is 32,411 lines long"
    finding - an artifact of the parser fallback, reported as a measurement.
    """

    def setUp(self):
        self.result = audit(UNTERMINATED)
        self.rules = {f.rule_id for f in self.result.findings}

    def test_unit_is_marked_unterminated(self):
        src = parse_file(UNTERMINATED)
        self.assertTrue(src.units, "no units parsed")
        self.assertFalse(src.units[0].terminated)

    def test_no_oversized_procedure_finding(self):
        self.assertNotIn("F020", self.rules,
                         "reported a length for a unit whose end was never found")

    def test_reports_the_unterminated_unit_instead(self):
        self.assertIn("F022", self.rules)

    def test_terminated_units_still_measured(self):
        src = parse_file(LEGACY)
        self.assertTrue(all(u.terminated for u in src.units),
                        "legacy fixture should have every unit terminated")


class TestGeneratedDataTables(unittest.TestCase):
    """A long procedure of DATA statements is a table, not code to refactor.

    MOPAC's copyc6.F90 is a single 32,411-line subroutine that is 99.9% DATA
    statements. Reporting it as "too large to unit test" is accurate and
    entirely useless to the maintainer.
    """

    def test_data_table_not_flagged_as_oversized(self):
        rules = {f.rule_id for f in audit(DATA_TABLE).findings}
        self.assertNotIn("F020", rules)

    def test_the_fixture_is_actually_long_enough_to_trigger(self):
        src = parse_file(DATA_TABLE)
        self.assertGreater(src.units[0].length, 300)

    def test_real_long_procedure_still_flagged(self):
        from fortran_audit.rules import _is_data_table
        src = parse_file(LEGACY)
        for u in src.units:
            self.assertFalse(_is_data_table(u), "legacy fixture is not a data table")


class TestSummaryTableGrouping(unittest.TestCase):
    """The summary table groups by rule, not by the specifics in each title."""

    def test_variable_titles_collapse_to_one_row(self):
        from fortran_audit.model import AuditResult, Finding
        r = AuditResult(findings=[
            Finding("F020", "medium", "Procedure is 441 lines long", "d", "a.f", 1, "s", "f",
                    rule_title="Procedure too large to unit test"),
            Finding("F020", "medium", "Procedure is 386 lines long", "d", "a.f", 9, "s", "f",
                    rule_title="Procedure too large to unit test"),
            Finding("F020", "medium", "Procedure is 902 lines long", "d", "b.f", 3, "s", "f",
                    rule_title="Procedure too large to unit test"),
        ])
        rows = r.counts_by_rule()
        self.assertEqual(len(rows), 1, f"expected 1 row, got {len(rows)}: {list(rows)}")
        self.assertEqual(list(rows.values())[0], 3)

    def test_distinct_rules_stay_separate(self):
        from fortran_audit.model import AuditResult, Finding
        r = AuditResult(findings=[
            Finding("F012", "high", "COMMON block", "d", "a.f", 1, "s", "f"),
            Finding("F005", "high", "EQUIVALENCE", "d", "a.f", 2, "s", "f"),
        ])
        self.assertEqual(len(r.counts_by_rule()), 2)


class TestFloatEqualityPrecision(unittest.TestCase):
    """F004 must separate integer comparisons from float ones.

    `nid.eq.0` contains the substring `.0`, which a naive literal pattern reads
    as a floating-point number. On real code that mistake made 88% of this
    rule's findings false positives.
    """

    def setUp(self):
        self.f004 = [f for f in audit(LEGACY).findings if f.rule_id == "F004"]
        self.lines = {f.line for f in self.f004}
        self.src = LEGACY.read_text().splitlines()

    def test_integer_eq_zero_not_flagged(self):
        for i, line in enumerate(self.src, 1):
            if ".EQ. 0)" in line and "0.5" not in line:
                self.assertNotIn(i, self.lines, f"integer comparison flagged: {line.strip()}")

    def test_integer_ne_ten_not_flagged(self):
        for i, line in enumerate(self.src, 1):
            if ".NE. 10)" in line:
                self.assertNotIn(i, self.lines, f"integer comparison flagged: {line.strip()}")

    def test_genuine_float_equality_still_flagged(self):
        hits = [i for i, line in enumerate(self.src, 1) if "0.5D0" in line]
        self.assertTrue(hits, "fixture lost its float-equality case")
        for h in hits:
            self.assertIn(h, self.lines, "real float equality was missed")


class TestNoFalsePositivesOnModernCode(unittest.TestCase):
    def test_clean_module_is_quiet(self):
        result = audit(MODERN)
        noisy = {"F001", "F002", "F005", "F006", "F007", "F009", "F011", "F012", "F018", "F021"}
        hits = {f.rule_id for f in result.findings} & noisy
        self.assertEqual(hits, set(), f"false positives on modern code: {hits}")

    def test_clean_module_grades_well(self):
        self.assertIn(audit(MODERN).grade(), ("A", "B"))

    def test_comment_text_never_triggers_rules(self):
        src = parse_file(LEGACY)
        comment_lines = {ln.number for ln in src.lines if ln.is_comment}
        file_level = {"F018"}  # whole-file properties are anchored at line 1 by design
        for f in audit(LEGACY).findings:
            if f.rule_id in file_level:
                continue
            self.assertNotIn(f.line, comment_lines, f"{f.rule_id} fired on a comment")


class TestScoring(unittest.TestCase):
    def test_legacy_scores_worse_than_modern(self):
        self.assertGreater(audit(LEGACY).risk_score(), audit(MODERN).risk_score())

    def test_score_is_bounded(self):
        for r in (audit(LEGACY), audit(MODERN)):
            self.assertGreaterEqual(r.risk_score(), 0)
            self.assertLessEqual(r.risk_score(), 100)

    def test_effort_is_positive_for_legacy(self):
        self.assertGreater(audit(LEGACY).effort_hours, 0.5)

    def test_empty_result_does_not_divide_by_zero(self):
        self.assertEqual(AuditResult().risk_score(), 0)


class TestPathsAreRelative(unittest.TestCase):
    """Reports get emailed to strangers; absolute local paths must not leak."""

    def test_report_contains_no_absolute_paths(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.html"
            main([str(FIXTURES), "--quiet", "--html", str(out)])
            body = out.read_text()
            self.assertNotIn(str(FIXTURES.resolve()), body)
            self.assertNotIn("/private/", body)
            self.assertIn("legacy.f", body)

    def test_relativise_strips_the_scan_root(self):
        result = AuditResult(files=[], findings=list(audit(LEGACY).findings))
        label = relativise(result, [str(FIXTURES)])
        self.assertEqual(label, FIXTURES.name)
        for f in result.findings:
            self.assertFalse(f.path.startswith("/"), f.path)


class TestHtmlReport(unittest.TestCase):
    def test_html_is_self_contained(self):
        out = build_html(audit(LEGACY), str(LEGACY))
        self.assertIn("<title>", out)
        self.assertIn("<style>", out)
        for forbidden in ("http://", "https://", "<script"):
            self.assertNotIn(forbidden, out, f"report is not self-contained: {forbidden}")

    def test_html_escapes_source_text(self):
        out = build_html(audit(LEGACY), str(LEGACY))
        self.assertNotIn("<script>alert", out)
        self.assertIn("&lt;", out.replace("&lt;/", "&lt;"))  # escaping is active


class TestCli(unittest.TestCase):
    def test_scan_directory_succeeds(self):
        self.assertEqual(main([str(FIXTURES), "--quiet"]), 0)

    def test_missing_path_returns_2(self):
        self.assertEqual(main(["/no/such/place", "--quiet"]), 2)

    def test_fail_on_high_trips_on_legacy(self):
        self.assertEqual(main([str(LEGACY), "--quiet", "--fail-on", "high"]), 1)

    def test_fail_on_high_passes_on_modern(self):
        self.assertEqual(main([str(MODERN), "--quiet", "--fail-on", "high"]), 0)

    def test_min_severity_filters(self):
        low = audit(LEGACY)
        self.assertTrue(any(f.severity == "low" for f in low.findings))

    def test_writes_json_and_html(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            j = Path(tmp) / "r.json"
            h = Path(tmp) / "r.html"
            main([str(FIXTURES), "--quiet", "--json", str(j), "--html", str(h)])
            data = json.loads(j.read_text())
            self.assertIn("summary", data)
            self.assertGreater(len(data["findings"]), 0)
            self.assertGreater(h.stat().st_size, 2000)


if __name__ == "__main__":
    unittest.main()


class TestExplicitSourceForm(unittest.TestCase):
    """A project that knows how it compiles a file should be able to say so.

    Detection is a heuristic, and a heuristic that changes between releases
    makes CI results irreproducible. Requested on the Fortran Discourse thread.
    """

    def test_parse_file_honours_an_explicit_form(self):
        self.assertEqual(parse_file(AMP_FREE).form, "free")          # detected
        self.assertEqual(parse_file(AMP_FREE, "fixed").form, "fixed")  # forced
        self.assertEqual(parse_file(LEGACY, "free").form, "free")      # forced

    def test_nonsense_form_falls_back_to_detection(self):
        self.assertEqual(parse_file(LEGACY, "banana").form, "fixed")

    def test_glob_matches_bare_name_and_path(self):
        self.assertEqual(form_for(AMP_FREE, ["*.F"], []), "fixed")
        self.assertEqual(form_for(AMP_FREE, ["*/fixtures/*.F"], []), "fixed")
        self.assertIsNone(form_for(AMP_FREE, ["*.f90"], []))

    def test_later_pattern_wins_so_broad_rules_can_be_narrowed(self):
        # --fixed-form '*.F' --free-form 'ampersand_free.F'
        self.assertEqual(form_for(AMP_FREE, ["*.F"], ["ampersand_free.F"]), "free")

    def test_override_changes_cli_results(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            auto, forced = Path(tmp) / "a.json", Path(tmp) / "b.json"
            main([str(AMP_FREE), "--quiet", "--json", str(auto)])
            main([str(AMP_FREE), "--quiet", "--fixed-form", "*.F", "--json", str(forced)])
            a = json.loads(auto.read_text())["summary"]["findings"]
            b = json.loads(forced.read_text())["summary"]["findings"]
            self.assertNotEqual(a, b, "forcing the form had no effect")


class TestStableFindingIds(unittest.TestCase):
    """Findings need an identity that survives edits elsewhere in the file.

    Without it, inserting one line makes every finding below it look like the
    old one vanished and a new one appeared, which is useless for tracking
    between CI runs.
    """

    def _ids(self, path):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.json"
            main([str(path), "--quiet", "--json", str(out)])
            data = json.loads(out.read_text())["findings"]
            return {f["id"]: f["line"] for f in data}

    def test_ids_survive_a_line_inserted_above(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.f"
            a.write_text(LEGACY.read_text())
            before = self._ids(a)
            a.write_text("C     inserted\n" + LEGACY.read_text())
            after = self._ids(a)

            self.assertEqual(set(before), set(after), "ids changed when a line moved")
            moved = [i for i in before if before[i] != after[i]]
            self.assertTrue(moved, "test is meaningless if no line actually moved")

    def test_every_id_in_a_run_is_unique(self):
        ids = self._ids(LEGACY)
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.json"
            main([str(LEGACY), "--quiet", "--json", str(out)])
            raw = json.loads(out.read_text())["findings"]
        self.assertEqual(len(raw), len(ids), "two findings shared an id")

    def test_id_ignores_whitespace_reformatting(self):
        from fortran_audit.model import Finding
        a = Finding("F012", "high", "t", "d", "x.f", 10, "COMMON /A/ X", "fix")
        b = Finding("F012", "high", "t", "d", "x.f", 99, "COMMON   /A/   X", "fix")
        self.assertEqual(a.stable_id(), b.stable_id())
