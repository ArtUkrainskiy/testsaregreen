"""poly check, the steps, races, commits, watch"""
import json
import os
import re
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.parse import unquote
from uuid import UUID

from support import GATEWAY_INCIDENT, LIKES, RunnerCase, net, services, shell, state

from runner import engines, incident, labs, testing
from runner.commands import app, check, infra, start, watch
from runner.errors import PolyError

HURL = "orange-opensource/hurl"
GREEN = "Success /work/tracks/x.hurl (3 request(s) in 10 ms)\nExecuted files:    1\nExecuted requests: 3 (300.0/s)\n"
RED = """error: Assert status code
  --> /work/tracks/social/04-likes/tests/stage1/10-likes.hurl:7:6
   |      ^^^ actual value is <404>

Failure /work/tracks/social/04-likes/tests/stage1/10-likes.hurl (1 request(s) in 8 ms)
--------------------------------------------------------------------------------
Executed files:    1
Executed requests: 1 (100.0/s)
"""


class Steps(RunnerCase):
    def setUp(self):
        super().setUp()
        self.shell.up = {"postgres"}
        self.shell.on(HURL, out=GREEN)

    def test_all_green(self):
        self.assertEqual(check.check(LIKES.id), 0)
        self.assertIn(f"all {len(LIKES.steps)} steps are green", self.printed())
        self.assertEqual(state.recall("last-check"), f"{LIKES.id} {len(LIKES.steps)}")

    def test_stops_at_the_first_red_step(self):
        self.shell.on("10-likes.hurl", out=RED, code=4)
        self.assertEqual(check.check(LIKES.id), 1)
        text = self.printed()
        self.assertEqual(text.count("← you are here"), 1)
        self.assertIn("tracks/social/04-likes/tests/stage1/10-likes.hurl:7:6", text)
        self.assertNotIn("/work/", text)
        self.assertNotIn("Executed", text)
        self.assertEqual(sum(HURL in command for command in self.shell.commands), 1)
        self.assertEqual(state.recall("last-check"), f"{LIKES.id} 0")

    def test_tests_that_send_nothing_are_not_green(self):
        self.shell.on(HURL, out="Executed files:    1\nExecuted requests: 0 (0.0/s)\n")
        self.assertEqual(check.check(LIKES.id), 1)
        self.assertIn("have sent no request", self.printed())

    def test_no_service_no_db(self):
        self.replace(net, "port_busy", lambda port: False)
        self.assertEqual(check.check(LIKES.id), 1)
        self.assertIn("nothing listens on", self.printed())
        self.shell.up = set()
        self.assertEqual(check.check(LIKES.id), 1)
        self.assertIn("no DB is running", self.printed())
        self.assertFalse(self.shell.ran(HURL))

    def test_fixtures_that_are_refused(self):
        profiles = labs.find("social/01")
        self.shell.on("seed.py", code=1, out="seed: 3 files\n  ✗ countries.json PUT /countries/DE: 500\n")
        self.assertEqual(check.check(profiles.id), 1)
        self.assertIn("✗ countries.json PUT /countries/DE: 500", self.printed())

    def test_only_tests_that_write_touch_the_import(self):
        this = self.imported()
        health = labs.find("social/01")
        testing.run_step(health, health.steps[0], "r1", [])
        self.assertNotIn("touched", this.read())
        testing.run_step(LIKES, LIKES.steps[0], "r1", [])
        self.assertEqual(this.read()["touched"], "tests")

    def test_a_race_runs_at_the_same_time(self):
        race = next(step for step in LIKES.steps if "[" in step.tests)
        testing.run_step(LIKES, race, "r1", [])
        self.assertTrue(any("--parallel" in command and "race" in command for command in self.shell.commands))

    def test_requests_are_counted_over_the_groups(self):
        race = next(step for step in LIKES.steps if "[" in step.tests)
        self.assertEqual(testing.run_step(LIKES, race, "r1", []).requests, 3 * len(race.groups(LIKES.tests)))

    def test_the_gateway_works_again_after_a_red_step(self):
        self.shell.up.add("push")
        self.shell.on(HURL, out=RED, code=4)
        modes = []
        self.replace(incident, "deploy", lambda lab: None)
        self.replace(infra, "mock_mode", lambda service, mode: modes.append((service.name, mode)))
        self.assertEqual(check.check(GATEWAY_INCIDENT.id), 1)
        self.assertEqual(modes, [("push", "{}")])


    def test_test_heals_the_mock_of_the_lab_after_failure(self):
        self.shell.up.update({"push", "search"})
        self.shell.on(HURL, out=RED, code=4)
        modes = []
        self.replace(infra, "mock_mode", lambda service, mode: modes.append((service.name, mode)))
        self.assertEqual(check.test("social/08"), 1)
        self.assertEqual(modes, [("search", "{}")])

    def test_a_gateway_that_is_gone_does_not_hide_the_red_step(self):
        self.shell.up.add("push")
        self.shell.on(HURL, out=RED, code=4)
        self.replace(incident, "deploy", lambda lab: None)

        def refused(*_, **__):
            raise ConnectionRefusedError("refused")
        self.replace(net, "request", refused)
        self.assertEqual(check.check(GATEWAY_INCIDENT.id), 1)
        self.assertIn("actual value is <404>", self.printed())


class Values(RunnerCase):
    def test_run_id_is_never_a_number(self):
        """Hurl guesses types: 220e47 would become a number."""
        for now in (0x6220E47, 0x6123456, 0x6ABCDEF):
            self.replace(testing.time, "time", lambda now=now: now)
            self.assertRegex(testing.new_run_id(), r"^r[0-9a-f]{6}$")

    def test_run_ids_differ_within_the_same_second(self):
        with patch.object(testing.time, "time", return_value=1700000000):
            self.assertEqual(len({testing.new_run_id() for _ in range(100)}), 100)

    def test_moments(self):
        values = testing.moments(datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(values["ago_23h59m50s"], "2026-02-28T12:00:10Z")
        self.assertEqual(values["in_8d"], "2026-03-09T12:00:00Z")

    def test_every_variable_of_the_tests_exists(self):
        import re
        known = set(testing._variables("r1")[1::2])
        known = {value.split("=")[0] for value in known}
        for lab in labs.all_labs():
            for file in lab.tests.rglob("*.hurl"):
                text = file.read_text()
                captured = set(re.findall(r"^(\w+): (?:jsonpath|header|body|status|regex|cookie|variable|duration|url|bytes)", text, re.MULTILINE))
                used = set(re.findall(r"\{\{\s*(\w+)", text))
                self.assertLessEqual({name for name in used if name.startswith(("ago_", "in_"))}, known, file)
                self.assertLessEqual(used - captured - known - {"newUuid", "newDate"}, set(), file)


class Watch(RunnerCase):
    def test_changes(self):
        (self.solutions / "node_modules").mkdir(parents=True)
        code, skipped = self.solutions / "app.py", self.solutions / "node_modules" / "x.js"
        for file in (code, skipped):
            file.touch()
            os.utime(file, (100, 100))
        initial = state.worktree_stamp(self.solutions)
        os.utime(skipped, (300, 300))
        self.assertEqual(state.worktree_stamp(self.solutions), initial)
        os.utime(code, (300, 300))
        self.assertNotEqual(state.worktree_stamp(self.solutions), initial)

    def test_an_incident_can_recover_from_a_broken_build_while_offline(self):
        self.solutions.mkdir()
        code = self.solutions / "app.py"
        code.touch()
        self.replace(net, "port_busy", lambda port: False)
        with patch.object(watch, "_key", side_effect=["", "", "q"]), patch.object(watch, "_check") as run:
            def check_once(lab):
                if code.exists():
                    code.unlink()
            run.side_effect = check_once
            watch.watch(GATEWAY_INCIDENT.id)
            self.assertEqual(run.call_count, 2)


class IncidentWorkspace(RunnerCase):
    def setUp(self):
        real = shell._execute
        super().setUp()
        self.replace(shell, "_execute", real)  # use the real diff on the temporary solutions

    @patch.dict(os.environ, POLY_PG_PORT="15499")
    def test_each_ticket_has_the_right_database_and_local_links(self):
        for lab in labs.all_labs():
            if not lab.is_incident:
                continue
            with self.subTest(lab=lab.id):
                incident.copy_code(lab)
                folder = incident.code(lab)
                ticket = (folder / "README.md").read_text()
                for text in (lab.heading, "## The ticket", "## What is checked", "15499", incident.database(lab)):
                    self.assertIn(text, ticket)
                links = [(folder / unquote(link)).resolve() for link in re.findall(r"\]\(([^)]+)\)", ticket)]
                self.assertIn(lab.path / "contract/openapi.yaml", links)
                if (folder / "CHANGELOG.md").exists():
                    self.assertIn(folder / "CHANGELOG.md", links)

    def test_start_adds_a_missing_ticket_and_keeps_notes_and_code(self):
        folder = incident.code(GATEWAY_INCIDENT)
        folder.mkdir(parents=True)
        (folder / "Dockerfile").write_text("mine")
        incident.copy_code(GATEWAY_INCIDENT)
        ticket = folder / "README.md"
        self.assertIn(GATEWAY_INCIDENT.heading, ticket.read_text())
        ticket.write_text("my notes")
        incident.copy_code(GATEWAY_INCIDENT)
        self.assertEqual(ticket.read_text(), "my notes")
        self.assertEqual((folder / "Dockerfile").read_text(), "mine")

    def test_diff_shows_service_changes_without_the_ticket(self):
        state.remember("lab", GATEWAY_INCIDENT.id)
        incident.copy_code(GATEWAY_INCIDENT)
        app.diff()
        self.assertIn("nothing is changed yet", self.printed())
        (incident.code(GATEWAY_INCIDENT) / "Dockerfile").write_text("mine\n")
        app.diff()
        self.assertIn("+mine", self.printed())
        self.assertNotIn("/README.md", self.printed())


class Incident(RunnerCase):
    def setUp(self):
        super().setUp()
        self.shell.up = {"postgres", "push"}
        self.replace(net, "port_busy", lambda port: False)
        self.shell.on("image inspect", out="sha-new\n")
        incident.copy_code(GATEWAY_INCIDENT)

    def test_the_first_start(self):
        incident.deploy(GATEWAY_INCIDENT)
        for command in ("docker build", "CREATE DATABASE incident_01", "docker run -d --init --name testsaregreen-app-1"):
            self.assertTrue(self.shell.ran(command), command)

    def test_the_same_code_is_not_restarted(self):
        self.shell.on("ps -q --filter 'name=^testsaregreen-app-1$'", out="id\n")
        self.shell.on("inspect -f '{{.Image}}'", out="sha-new\n")
        incident.deploy(GATEWAY_INCIDENT)
        self.assertFalse(self.shell.ran("docker run -d"))
        self.shell.on("inspect -f '{{.Image}}'", out="sha-old\n")
        incident.deploy(GATEWAY_INCIDENT)
        self.assertTrue(self.shell.ran("docker run -d"))

    def test_a_dead_second_copy_is_started_again(self):
        two = labs.find("incidents/02")
        incident.copy_code(two)
        self.shell.on("inspect -f '{{.Image}}'", out="sha-new\n")
        self.shell.on("ps -q --filter 'name=^testsaregreen-app-1$'", out="id\n")
        incident.deploy(two)
        self.assertTrue(self.shell.ran("--name testsaregreen-app-2"))
        self.shell.commands.clear()
        self.shell.on("ps -q --filter 'name=^testsaregreen-app-2$'", out="id\n")
        incident.deploy(two)
        self.assertFalse(self.shell.ran("docker run -d"))

    def test_start_points_to_the_working_ticket(self):
        start.start(["incidents/02"])
        self.assertIn(str(self.solutions / "incidents/02-wrong-counters/README.md"), self.printed())

    def test_problems(self):
        self.shell.on("docker build", code=1, err="SyntaxError")
        with self.assertRaisesRegex(PolyError, "does not build.*\n.*SyntaxError"):
            incident.deploy(GATEWAY_INCIDENT)
        self.shell.on("docker build")
        self.replace(net, "port_busy", lambda port: True)
        with self.assertRaisesRegex(PolyError, "port 8080 is taken"):
            incident.deploy(GATEWAY_INCIDENT)

    def test_a_service_that_dies(self):
        self.replace(net, "healthy", lambda *_, **__: False)
        self.shell.on("docker logs", out="no such table\n")
        with self.assertRaisesRegex(PolyError, "does not answer"):
            incident.deploy(GATEWAY_INCIDENT)
        self.assertIn("no such table", self.printed())

    def test_two_copies(self):
        incident.copy_code(labs.find("incidents/02"))
        incident.deploy(labs.find("incidents/02"))
        self.assertTrue(self.shell.ran("--name testsaregreen-app-2"))
        self.assertTrue(self.shell.ran("127.0.0.1:18082:8080"))

    def test_the_load_generator_is_removed_whatever_happens(self):
        def interrupted():
            raise KeyboardInterrupt
        self.shell.on("docker run --rm --init", do=interrupted)
        with self.assertRaises(KeyboardInterrupt):
            incident.load(GATEWAY_INCIDENT, "check")
        self.assertIn("docker rm -f poly-k6", self.shell.commands[-1])

    def test_a_load_that_sends_nothing_is_not_green(self):
        step = labs.Step("load", "Load", "g", "@load")
        self.assertFalse(testing.run_step(GATEWAY_INCIDENT, step, "r1", []).passed)
        self.shell.on("incident.js", out="906 requests, 0 failed\n")
        self.assertEqual(testing.run_step(GATEWAY_INCIDENT, step, "r1", []).requests, 906)

    def test_right_answers_may_cost_too_much(self):
        step = labs.find("incidents/03").steps[1]
        for after, passed, text in ((100 + 3 * step.reads, True, ""), (103 + 3 * step.reads, False, "reads 10,001 pages"), (5, False, "was reset")):
            with self.subTest(after):
                counted = iter((100, after))
                self.shell.on(HURL, out=GREEN)
                self.replace(engines.Postgres, "pages_read", lambda db, name, counted=counted: next(counted))
                outcome = testing.run_step(labs.find("incidents/03"), step, "r1", [])
                self.assertEqual(outcome.passed, passed)
                self.assertIn(text, outcome.output)

    def test_wrong_answers_are_shown_whatever_they_cost(self):
        self.shell.on("pg_stat_statements", out="100\n")
        self.shell.on(HURL, out=RED, code=4)
        outcome = testing.run_step(labs.find("incidents/03"), labs.find("incidents/03").steps[1], "r1", [])
        self.assertIn("Assert status code", outcome.output)
        self.assertNotIn("pages", outcome.output)


class Release(RunnerCase):
    """An incident with two versions: production and the learner's release."""
    POST = str(UUID(int=1))
    COMMENT = str(UUID(int=2))
    WRITES = (f"activity publish {POST} {POST} 2026-01-02T03:04:05Z 2.3 user_1\n"
              f"activity pair {POST} {COMMENT} 2026-01-02T03:04:06Z 2.3 user_5\nactivity count 2\n")

    def setUp(self):
        super().setUp()
        self.lab = labs.find("incidents/04")
        self.shell.up = {"postgres"}
        self.replace(net, "port_busy", lambda port: False)
        self.replace(incident.time, "sleep", lambda seconds: None)
        self.shell.on("image inspect", out="sha\n")
        self.shell.on("config --images", out="postgres:17.6\n")
        self.shell.on("docker wait", out="0\n")
        self.shell.on("docker logs poly-k6", out=self.WRITES + "720 requests, 0 failed\n")
        self.replace(net, "request", self.answer)
        self.shell.on("SELECT datname", out="incident_04\nincident_04_before\n")
        incident.copy_code(self.lab)

    @staticmethod
    def answer(method, url, **_):
        if url.endswith("/comments"):
            return json.dumps({"items": [{"id": Release.COMMENT, "text": "nice", "author": "user_5", "created_at": "2026-01-02T03:04:06Z"}]})
        return json.dumps({"id": Release.POST, "text": "a new post", "author": "user_1", "comment_count": 1,
                           "created_at": "2026-01-02T03:04:05Z", "last_activity_at": "2026-01-02T03:04:06+00:00"})

    def test_rollout_needs_evidence_even_when_k6_exits_successfully(self):
        self.shell.on("docker logs poly-k6", out="720 requests, 0 failed\n")
        result = incident.load(self.lab, "check")
        self.assertFalse(result.ok)
        self.assertIn("no post and subsequent comment", result.err)

    def test_activity_is_checked_after_the_release_is_ready_and_can_converge(self):
        order = []

        def wait(copy, *args):
            order.append(copy)
            return True

        def answer(method, url, **options):
            self.assertIn(2, order)
            if "retry" not in order:
                order.append("retry")
                return '{"last_activity_at":null}'
            return self.answer(method, url, **options)

        self.replace(incident, "_wait", wait)
        self.replace(net, "request", answer)
        result = incident.load(self.lab, "check")
        self.assertTrue(result.ok)
        self.assertIn("retry", order)
        self.assertEqual(result.out, "720 requests, 0 failed\n")

    def test_a_missing_comment_cannot_pass_even_with_the_right_timestamp(self):
        self.replace(net, "request", lambda method, url, **kw: '{"items":[]}' if url.endswith("/comments") else self.answer(method, url))
        clock = iter([0, 6])
        self.replace(incident.time, "monotonic", lambda: next(clock))
        self.assertIn("missing comment", incident._check_activity(self.WRITES.splitlines()))

    def test_earlier_acknowledged_comment_cannot_disappear_or_change_id(self):
        missing = str(UUID(int=3))
        for stamp in ("05", "06"):  # same timestamp as the final comment is possible
            rows = self.WRITES.splitlines()[:-1] + [f"activity comment {self.POST} {missing} 2026-01-02T03:04:{stamp}Z 2.4", "activity count 3"]
            with patch.object(incident.time, "monotonic", side_effect=[0, 6]):
                self.assertIn(f"missing comment {missing}", incident._check_activity(rows))

    def test_valid_comments_with_the_same_time_can_both_be_confirmed(self):
        other = str(UUID(int=3))
        rows = self.WRITES.splitlines()[:-1] + [f"activity comment {self.POST} {other} 2026-01-02T03:04:06Z 2.4", "activity count 3"]

        def answer(method, url, **options):
            response = json.loads(self.answer(method, url, **options))
            if url.endswith("/comments"):
                response["items"].append({**response["items"][0], "id": other})
            else:
                response["comment_count"] = 2
            return json.dumps(response)

        self.replace(net, "request", answer)
        self.assertEqual(incident._check_activity(rows), "")

    def test_rollout_checks_both_versions_for_content_and_counts(self):
        for copy in (1, 2):
            for key, value in (("text", "lost"), ("author", "user_6"), ("comment_count", 0), ("comment_count", True)):
                def answer(method, url, copy=copy, key=key, value=value, **options):
                    row = json.loads(self.answer(method, url, **options))
                    if url.startswith(incident.url(copy) + "/"):
                        if url.endswith("/comments") and key != "comment_count":
                            row["items"][0][key] = value
                        elif key == "comment_count":
                            row[key] = value
                    return json.dumps(row)

                with patch.object(net, "request", answer), patch.object(incident.time, "monotonic", side_effect=[0, 6]):
                    message = incident._check_activity(self.WRITES.splitlines())
                self.assertIn("2.3:" if copy == 1 else "2.4:", message)
                self.assertIn(key, message)

    def test_a_truncated_log_or_duplicate_acknowledgement_is_not_evidence(self):
        rows = self.WRITES.splitlines()
        self.assertIn("incomplete", incident._check_activity(rows[:-1]))
        self.assertIn("incomplete", incident._check_activity([*rows[:-1], "activity count 3"]))
        self.assertIn("duplicate ID", incident._check_activity([*rows, rows[1]]))
        self.assertIn("no post", incident._check_activity(self.WRITES.replace("2.3", "2.4").splitlines()))

    def test_slow_first_sweep_never_reports_unvisited_posts_as_lost(self):
        rows = []
        for i in range(101):
            post, comment = UUID(int=i * 2 + 1), UUID(int=i * 2 + 2)
            rows += [f"activity publish {post} {post} 2026-01-02T03:04:05Z 2.3", f"activity pair {post} {comment} 2026-01-02T03:04:06Z 2.3"]
        calls = []

        def answer(method, url, **kwargs):
            calls.append(url)
            post = UUID(url.split("/posts/")[1].split("/")[0])
            return self.answer(method, url).replace(self.POST, str(post)).replace(self.COMMENT, str(UUID(int=post.int + 1)))

        self.replace(net, "request", answer)
        self.replace(incident.time, "monotonic", lambda: 0.04 * len(calls))
        self.assertEqual(incident._check_activity([*rows, "activity count 202"]), "")
        self.assertEqual(len(calls), 404)  # both versions

    def test_only_production_is_started(self):
        incident.deploy(self.lab)
        self.assertTrue(self.shell.ran("--name testsaregreen-app-1"))
        self.assertFalse(self.shell.ran("--name testsaregreen-app-2"))

    def test_test_rebuilds_before_touching_the_database(self):
        self.shell.on(HURL, out=GREEN)
        self.assertEqual(check.test(self.lab.id), 0)
        build = f"docker build -t {incident.app_image()} {incident.code(self.lab)}"
        self.assertLess(self.shell.position(build), self.shell.position("DROP DATABASE"))

    def test_test_build_failure_cannot_run_a_stale_release(self):
        self.shell.on(f"docker build -t {incident.app_image()} ", code=1)
        with self.assertRaises(PolyError):
            check.test(self.lab.id)
        self.assertFalse(self.shell.ran("DROP DATABASE"))
        self.assertFalse(self.shell.ran(HURL))

    def test_app_restart_builds_the_edited_release_before_rollout(self):
        state.remember("lab", self.lab.id)
        incident.deploy(self.lab)
        folder = incident.code(self.lab)
        (folder / "migrations" / "004_revision.sql").write_text("SELECT 1;")
        self.shell.commands.clear()

        app.restart()

        build = f"docker build -t {incident.app_image()} {folder}"
        self.assertIn(build, self.shell.commands)
        self.assertLess(self.shell.position(build), self.shell.position("DROP DATABASE"))
        run = next(cmd for cmd in self.shell.commands if "--name testsaregreen-app-2" in cmd)
        self.assertEqual(run.split()[-1], incident.app_image())

    def test_a_database_that_is_not_complete_is_not_used(self):
        self.shell.on("SELECT datname", out="incident_04_unfinished\n")
        incident.deploy(self.lab)
        self.assertLess(self.shell.position("DROP DATABASE IF EXISTS incident_04_unfinished"), self.shell.position("RENAME TO incident_04_before"))
        self.assertLess(self.shell.position("RENAME TO incident_04_before"), self.shell.position("TEMPLATE incident_04_before"))

    def test_resume_release_preserves_the_working_database(self):
        self.shell.on("SELECT datname", out="incident_04_before\nincident_04\n")
        incident.deploy(self.lab)
        self.assertTrue(self.shell.ran("--name testsaregreen-app-1"))
        self.assertFalse(self.shell.ran("DROP DATABASE"))

    def test_every_rollout_begins_with_the_data_from_before(self):
        self.assertEqual(incident.roll_out(self.lab), "")
        order = ["DROP DATABASE IF EXISTS incident_04 ", "TEMPLATE incident_04_before", "--name testsaregreen-app-1", "--name testsaregreen-app-2"]
        places = [self.shell.position(text) for text in order]
        self.assertEqual(places, sorted(places))

    def test_a_release_that_does_not_come_up(self):
        self.replace(net, "healthy", lambda url, **_: not url.endswith(":18082"))
        self.shell.on("docker logs --tail", out="syntax error in 003\n")
        self.assertIn("syntax error in 003", incident.roll_out(self.lab))
        result = incident.load(self.lab, "check")
        self.assertFalse(result.ok)
        self.assertIn("syntax error in 003", result.err)

    def test_the_load(self):
        self.assertTrue(incident.load(self.lab, "check").ok)
        places = [self.shell.position(text) for text in ("--name poly-k6", f"--name {incident.analyst()}", "--name testsaregreen-app-2", "docker wait poly-k6")]
        self.assertEqual(places, sorted(places))

    def test_the_report_must_not_be_cut_off(self):
        self.shell.on(f"docker wait {incident.analyst()}", out="2\n")
        self.shell.on(f"docker logs {incident.analyst()}", err="terminating connection\n")
        result = incident.load(self.lab, "check")
        self.assertFalse(result.ok)
        self.assertIn("the report of the analysts was cut off: terminating connection", result.err)
        self.assertTrue(incident.load(self.lab, "reproduce").ok)           # it only shows what happens

    def test_everything_is_removed_whatever_happens(self):
        def interrupted():
            raise KeyboardInterrupt
        self.shell.on("docker wait", do=interrupted)
        with self.assertRaises(KeyboardInterrupt):
            incident.load(self.lab, "check")
        self.assertIn("docker rm -f poly-k6", self.shell.commands[-2])
        self.assertIn(incident.analyst(), self.shell.commands[-1])


class Services(RunnerCase):
    def test_down_keeps_unrelated_services_and_data(self):
        for wipe in (False, True):
            self.shell.up = {"postgres", "redpanda", "grafana"}
            self.shell.on("docker volume ls", out="testsaregreen-pg-data\n")
            pg, mysql = self.imported(), self.imported("mysql")
            infra.db_down(wipe)
            self.assertEqual(self.shell.up, {"redpanda", "grafana"})
            self.assertTrue(self.shell.ran("docker compose --project-name testsaregreen"))
            self.assertFalse(self.shell.ran("--remove-orphans"))
            self.assertEqual(self.shell.ran("docker volume rm testsaregreen-pg-data"), wipe)
            self.assertEqual(pg.file.exists(), not wipe)
            self.assertTrue(mysql.file.exists())

    def test_wipe_requires_one_running_engine_and_a_project_volume(self):
        self.shell.on("docker volume ls", out="")
        for up in (set(), {"postgres", "mysql"}, {"postgres"}):
            self.shell.up = up
            with self.subTest(up), self.assertRaises(PolyError):
                infra.db_down(True)
            self.assertFalse(self.shell.ran("rm "))

    def test_failed_wipe_keeps_import(self):
        self.shell.up = {"postgres"}
        self.shell.on("docker volume ls", out="testsaregreen-pg-data\n")
        self.shell.on("docker volume rm", code=1)
        this = self.imported()
        with self.assertRaises(PolyError):
            infra.db_down(True)
        self.assertTrue(this.file.exists())

    def test_failed_reset_blocks_resume_until_a_successful_reset(self):
        self.shell.up = {"postgres"}
        pg = services.ALL["postgres"]
        for failure in ("DROP DATABASE", "CREATE DATABASE", "00-init.sql"):
            self.imported()
            state.mark_restored(pg, "before")
            self.shell.on(failure, code=1)
            with self.subTest(failure), self.assertRaises(PolyError):
                infra.db_reset()
            self.assertIsNone(state.restored_snapshot(pg))
            with self.assertRaisesRegex(PolyError, "reset.*did not finish"):
                state.imported(pg)
            self.shell.on(failure)
            infra.db_reset()
            self.assertIsNone(state.imported(pg))

    def test_one_db_at_a_time(self):
        self.shell.up = {"mysql", "push"}
        infra.up(services.DB, "postgres")
        self.assertEqual(self.shell.up, {"postgres", "push"})

    def test_reset_forgets_the_import(self):
        self.shell.up = {"postgres"}
        this, other = self.imported("postgres"), self.imported("mysql")
        infra.db_reset()
        self.assertFalse(this.file.exists())
        self.assertTrue(other.file.exists())

    def test_which_mock(self):
        self.shell.up = {"push", "search"}
        with self.assertRaisesRegex(PolyError, "say which: push, search"):
            infra.mock("url", [])
        infra.mock("url", ["search"])
        self.assertIn("18091", self.printed())
        with self.assertRaisesRegex(PolyError, "unknown: serach"):
            infra.mock("down", ["serach"])
