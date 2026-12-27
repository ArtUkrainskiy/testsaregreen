"""Feedback must describe the attempt that actually ran, without reissuing requests."""
import json
from unittest.mock import patch

from support import GATEWAY_INCIDENT, LIKES, RunnerCase, config, net, shell, state

from runner import feedback, incident, labs, services
from runner.commands import check, progress
from runner.errors import PolyError

HURL = "orange-opensource/hurl"


def report(filename, assertions):
    request = {"method": "GET", "url": "http://localhost:8080/posts/ab123?viewer=private",
               "headers": [{"name": "Cookie", "value": "private"}]}
    entry = {"asserts": [{"success": False, "line": n, "message": message} for n, message in assertions],
             "calls": [{"request": request}], "captures": [{"name": "id", "value": "private"}]}
    return json.dumps({"filename": filename, "success": False, "entries": [entry]})


def mismatch(actual, expected):
    return f"Assert failure\n  |   actual:   {actual}\n  |   expected: {expected}\n  |"


class FailedRequests(RunnerCase):
    def setUp(self):
        super().setUp()
        self.replace(config, "TRACKS", self.poly.parent)
        self.source = config.TRACKS / "example.hurl"
        self.source.write_text('GET {{host}}/posts/{{id}}\nHTTP 200\n[Asserts]\njsonpath "$.likes" == 20\n'
                               'jsonpath "$.title" == "a"\nduration < 1000\n')
        self.name = "/work/tracks/example.hurl"

    def test_shows_actual_path_and_both_assertions_without_storing_response_text(self):
        data = report(self.name, [(4, mismatch("integer <9>", "integer <20>")),
                                  (5, mismatch("string <private>", "string <a>"))])
        issue = feedback.hurl(data, [self.source])
        self.assertIn("GET /posts/ab123", issue.detail)
        self.assertNotIn("viewer", issue.detail)
        self.assertIn("$.likes", issue.detail)
        self.assertIn("got 9", issue.detail)
        self.assertIn("$.title", issue.detail)
        self.assertIn(f"{self.source}:4", issue.detail)
        self.assertIn("expected 20", issue.summary)
        self.assertNotIn("private", issue.summary)
        self.assertNotIn("ab123", issue.summary)

    def test_duration_preserves_the_operator_and_units(self):
        data = report(self.name, [(6, mismatch("integer <3001>", "less than integer <1000>"))])
        issue = feedback.hurl(data, [self.source])
        self.assertIn("less than 1000 ms", issue.summary)
        self.assertIn("got 3001 ms", issue.summary)

    def test_parallel_failures_are_counted_and_output_is_bounded(self):
        failure = report(self.name, [(2, "Assert status code\n| ^^^ actual value is <503>")])
        issue = feedback.hurl("\n".join([failure] * 20), [self.source])
        self.assertIn("expected 200", issue.summary)
        self.assertIn("got 503", issue.summary)
        self.assertIn("First reported failure", issue.detail)
        self.assertIn("First reported failure", issue.summary)
        self.assertIn("19 more", issue.detail)
        self.assertEqual(issue.detail.count("GET "), 1)

    def test_unrecognized_reports_keep_the_text_diagnostic(self):
        for text in ("bad", "{}", "[]", report(self.name, [(900, "bad")]), report("/unknown", [(1, "bad")])):
            self.assertIsNone(feedback.hurl(text, [self.source]))

    def test_load_summary_names_the_failed_release_condition(self):
        for problem, kind in (("the report of the analysts was cut off: private", "analytics"),
                              ("the new version does not answer at private", "release_down")):
            issue = feedback.load("720 requests, 99% of them within 12 ms, 0 failed\n" + problem, 720)
            self.assertEqual(issue.kind, kind)
            self.assertNotIn("private", issue.summary)
            self.assertNotIn("0 failed", issue.summary)

    def test_write_integrity_failures_take_priority_over_green_load_metrics(self):
        text = "720 requests, 99% of them within 100 ms, 0 failed\n2.4: 2 posts failed verification, e.g. /posts/private: missing comment id"
        issue = feedback.load(text, 720)
        self.assertEqual(issue.kind, "write_integrity")
        self.assertIn("missing comment", issue.detail)
        self.assertNotIn("private", issue.summary)
        self.assertIn("acknowledged writes", issue.summary)
        self.assertEqual(feedback.load("cannot verify writes during the release: incomplete activity log", 720).kind, "write_log")

    def test_load_measurements_and_no_traffic_are_distinct(self):
        issue = feedback.load("900 requests, 99% of them within 2401 ms, 3 failed (POST: 3)\n", 900)
        self.assertIn("2401 ms", issue.summary)
        self.assertIn("3 failed", issue.summary)
        self.assertEqual(feedback.load("k6 unavailable", 0).kind, "load_start")


class Attempts(RunnerCase):
    def setUp(self):
        super().setUp()
        self.shell.up.add("postgres")
        self.replace(config, "PROJECT_ROOT", self.solutions)
        self.solutions.mkdir()
        state.remember("lab", LIKES.id)

    def latest(self, lab=LIKES):
        return json.loads(max((self.poly / "checks" / lab.id).glob("*.json")).read_text())

    def test_missing_service_cannot_replace_an_achievement_or_fail_a_step(self):
        with state.attempt(LIKES) as result:
            result["passed"] = 2
        self.replace(net, "port_busy", lambda port: False)
        self.assertEqual(check.check(None), 1)
        last = self.latest()
        self.assertEqual((last["status"], last["reason"]), ("blocked", "service"))
        self.assertNotIn("step", last)
        self.assertNotIn("passed", last)
        self.assertEqual(state.recall("best-" + LIKES.id), f"2/{len(LIKES.steps)}")
        self.assertNotIn("← you are here", self.printed())
        self.assertNotIn("check -v", self.printed())
        self.assertFalse(self.shell.ran(HURL))
        progress.show(None)
        self.assertIn("nothing listens on", self.printed())

    def test_missing_mock_is_reported_before_deployment(self):
        self.assertEqual(check.check(GATEWAY_INCIDENT.id), 1)
        last = self.latest(GATEWAY_INCIDENT)
        self.assertEqual(last["reason"], "dependencies")
        self.assertEqual(last["status"], "blocked")
        self.assertIn("push", last["summary"])
        self.assertFalse(self.shell.ran("docker build"))

    def test_no_docker_is_recorded_and_has_no_score(self):
        self.shell.on("docker info", code=1)
        with self.assertRaises(PolyError):
            check.check(None)
        self.assertEqual(self.latest()["reason"], "docker")
        self.assertNotIn("passed", self.latest())

    def test_check_all_records_unavailable_docker_without_losing_a_best_score(self):
        with state.attempt(LIKES) as result:
            result["passed"] = len(LIKES.steps)
        best = state.recall("best-" + LIKES.id)
        self.shell.on("docker info", code=1)
        with self.assertRaises(PolyError):
            check.check(None, everything=True)
        self.assertEqual(self.latest()["reason"], "docker")
        self.assertEqual(self.latest()["status"], "error")
        self.assertEqual(state.recall("best-" + LIKES.id), best)

    def test_build_error_keeps_raw_log_out_of_progress(self):
        self.shell.up.add("push")
        failure = shell.CommandFailed(shell.Result(["docker", "build"], 1, err="private build log"))
        with patch.object(incident, "deploy", side_effect=failure), self.assertRaises(PolyError):
            check.check(GATEWAY_INCIDENT.id)
        last = self.latest(GATEWAY_INCIDENT)
        self.assertEqual(last["reason"], "build")
        self.assertNotIn("private", str(last))
        self.assertFalse(self.shell.ran(HURL))

    def test_verbose_keeps_raw_output_and_progress_keeps_only_safe_evidence(self):
        lab = labs.find("social/01")
        state.remember("lab", lab.id)
        file = lab.steps[0].groups(lab.tests)[0].files[0]
        line = file.read_text().splitlines().index("HTTP 200") + 1
        text = report(f"/work/tracks/{file.relative_to(config.TRACKS)}", [(line, "actual value is <503>")])
        self.shell.on(HURL, out=text, err="raw trace\nExecuted requests: 1\n", code=4)
        self.assertEqual(check.check(None, verbose=True), 1)
        self.assertEqual(sum(HURL in c for c in self.shell.commands), 1)
        self.assertIn("raw trace", self.printed())
        self.assertIn("got 503", self.printed())
        self.assertNotIn("private", self.printed())
        last = self.latest(lab)
        self.assertEqual(last["reason"], "assertion")
        self.assertNotIn("raw trace", str(last))
        self.assertNotIn("private", str(last))
        self.assertIn("got 503", last["summary"])
        self.assertTrue(last["test"].endswith(f"{file.name}:{line}"))
        progress.show(None)
        self.assertEqual(self.printed().count(f"{file}:{line}"), 2)
        with state.attempt(lab) as result:
            result["passed"] = len(lab.steps)
        self.assertFalse(state.recall(f"summary-{lab.id}"))

    def test_service_disappearance_between_steps_keeps_the_last_completed_step(self):
        self.replace(net, "port_busy", lambda port: not self.shell.ran(HURL))
        self.shell.on(HURL, out="Executed requests: 1\n")
        self.assertEqual(check.check(None), 1)
        last = self.latest()
        self.assertEqual((last["status"], last["reason"], last["passed"]), ("failed", "service", 1))

    def test_port_collision_cannot_stop_the_current_database(self):
        with self.assertRaisesRegex(PolyError, "already in use"):
            services.start(services.ALL["mysql"])
        self.assertIn("postgres", self.shell.up)
        self.assertFalse(self.shell.ran("docker compose"))
