"""Expose only measurements the lab actually checks."""
import json
from unittest.mock import patch

from support import RunnerCase, config, labs, state

from runner import engines, incident, measurements, testing
from runner.commands import check, progress
from runner.measurements import Measure


class Measurements(RunnerCase):
    def setUp(self):
        super().setUp()
        self.shell.up = {"postgres"}
        self.shell.on("orange-opensource/hurl", out="Executed requests: 3\n")

    def latest(self, lab):
        return state.check_record(lab, state.recall(f"started-{lab.id}"))

    def test_correctness_only_incident_has_no_performance_score(self):
        lab = labs.find("incidents/02")
        with patch.object(incident, "deploy"):
            self.assertTrue(check.check_lab(lab, False))
        progress.show(lab.id)
        self.assertEqual(self.latest(lab)["status"], "passed")
        self.assertNotIn("measurements", self.latest(lab))
        self.assertNotIn("target ", self.printed())

    def test_only_explicit_duration_assertions_count(self):
        self.replace(config, "TRACKS", self.poly.parent)
        file = config.TRACKS / "probe.hurl"
        file.write_text('duration < 1000\njsonpath "$.duration_ms" == 42\nduration <= 500 # fast\n')

        def entry(line, us):
            return {"asserts": [{"line": line}], "calls": [{"timings": {"total": us}}]}

        def report(*entries):
            return json.dumps({"filename": "/work/tracks/probe.hurl", "entries": entries})

        self.assertEqual(measurements.hurl(report(entry(2, 9999999)), [file]), ())
        self.assertEqual(measurements.hurl("{bad", [file]), ())
        first = measurements.hurl(report(entry(1, 125999), entry(2, 9999999), entry(3, 500000)), [file])
        second = measurements.hurl(report(entry(1, 1000000), entry(1, 333000)), [file])
        slow, fast = measurements.combine([*first, *second])
        self.assertEqual(slow, Measure("Slowest request", 1000, "ms", "<", 1000, 3))
        self.assertEqual(fast, Measure("Slowest request", 500, "ms", "<=", 500, 1))
        self.assertNotIn("below", slow.text())
        self.assertIsNone(slow.compared(first[0]).previous)

    def test_page_budget_is_not_rounded_down(self):
        lab = labs.find("incidents/03")
        for total, passes in ((30000, True), (30001, False)):
            with patch.object(engines.Postgres, "pages_read", side_effect=[0, total]):
                result = testing.run_step(lab, lab.steps[1], "run", [])
            self.assertEqual(result.passed, passes)
            self.assertEqual(result.measures[0].value, total / 3)

    def test_page_budget_reported_even_on_success(self):
        lab = labs.find("incidents/03")
        with patch.object(engines.Postgres, "pages_read", side_effect=[100, 3100]):
            result = testing.run_step(lab, lab.steps[1], "run", [])
        self.assertTrue(result.passed)
        self.assertEqual(result.measures, (Measure("Database reads", 1000, "pages/request", "<=", 10000),))
        self.assertIn("9,000 below", result.measures[0].text())

    def test_load_summary_is_optional_and_does_not_change_the_verdict(self):
        lab = labs.find("incidents/03")
        step = labs.Step("load", "Load", "g", "@load")
        for code in (0, 99):
            self.shell.on("incident.js", code=code, out='906 requests\npoly-measures [["ordinary p95",234.2,"ms","<",500]]\n')
            result = testing.run_step(lab, step, "run", [])
            self.assertEqual(result.passed, code == 0)
            self.assertEqual(result.measures, (Measure("ordinary p95", 234.2, "ms", "<", 500),))
            self.assertEqual(result.output, "906 requests\n")
        self.assertEqual(measurements.load("table\npoly-measures broken\npoly-measures [[\"x\",null,\"ms\",\"<\",500]]\n"), ("table\n", ()))

    def test_no_load_means_no_latency_or_error_score(self):
        lab = labs.find("incidents/03")
        self.shell.on("incident.js", out='0 requests\npoly-measures [["Failed requests",0,"","==",0]]\n')
        result = testing.run_step(lab, labs.Step("load", "Load", "g", "@load"), "run", [])
        self.assertFalse(result.passed)
        self.assertEqual(result.measures, ())

    def test_different_limits_and_incomplete_reports_do_not_hide_current_values(self):
        lab = labs.find("incidents/03")
        metric = Measure("ordinary p95", 500.001, "ms", "<", 500)
        with state.attempt(lab) as result:
            result["passed"] = 3
            result["measurements"] = measurements.record(lab, "postgres", {"load": (metric,)}, None)
        self.assertIn(" 0.001 over", metric.text())
        now = (Measure("ordinary p95", 310, "ms", "<", 500), Measure("Failed requests", 0, "", "==", 0))
        record = measurements.record(lab, "postgres", {"load": now}, state.recall(f"started-{lab.id}"))
        self.assertEqual([m.previous for m in measurements.read(record, "load")], [500.001, None])
        self.assertIsNone(Measure("ordinary p95", 310, "ms", "<", 800).compared(metric).previous)

    def test_progress_compares_compatible_attempts_only_and_drops_stale_data(self):
        lab = labs.find("incidents/03")
        step = lab.steps[1].id

        def green(value):
            return check.Progress(len(lab.steps), measures={step: (Measure("Database reads", value, "pages/request", "<=", 10000),)})

        with patch.object(incident, "deploy"), patch.object(check, "_walk", side_effect=[green(4500), green(1300)]):
            self.assertTrue(check.check_lab(lab, False))
            self.assertTrue(check.check_lab(lab, False))
        self.assertIn("4,500 → 1,300 pages/request", self.printed())
        self._screen.truncate(0)
        self._screen.seek(0)
        commands = list(self.shell.commands)
        progress.show(lab.id)
        self.assertEqual(self.shell.commands, commands)
        self.assertIn("4,500 → 1,300 pages/request", self.printed())
        changed = measurements.record(lab, "mysql", green(500).measures, state.recall(f"started-{lab.id}"))
        self.assertIsNone(measurements.read(changed, step)[0].previous)
        self.shell.up.clear()
        self.assertFalse(check.check_lab(lab, False))
        self.assertNotIn("measurements", self.latest(lab))
