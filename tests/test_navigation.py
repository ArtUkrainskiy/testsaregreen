"""Navigating between projects should never change the selected lab or require a running service."""
import os
import sys
from pathlib import Path
from unittest.mock import patch

from support import RunnerCase, config, services, state

from runner import cli, labs, workspace
from runner.commands import infra, progress, projects
from runner.errors import PolyError


class Navigation(RunnerCase):
    def setUp(self):
        super().setUp()
        self.base = self.poly.parent
        self.env = patch.dict(os.environ, {"POLY_HOME": str(self.base / "home")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.replace(sys.stdin, "isatty", lambda: True)
        self.replace(sys.stdout, "isatty", lambda: True)
        self.replace(Path, "cwd", classmethod(lambda cls: self.base))
        self.replace(workspace, "_free", lambda port: True)

    def register(self, name, task):
        root = self.base / name
        root.mkdir(parents=True)
        lab = labs.find(task)
        (root / "poly.toml").write_text(f'format = 1\nlab = "{lab.id}"\nengine = "postgres"\n')
        project = workspace.bind(root, lab, True)
        (project.directory / "state").write_text(f"lab={lab.id}\n")
        return project

    def choose(self, arguments, *answers):
        with patch("builtins.input", side_effect=answers):
            return projects.menu(cli.parse(arguments))

    def test_back_and_select_named_copy(self):
        first = self.register("one/social", "social/01")
        second = self.register("two/social", "social/03")
        order = projects._entries()
        pick = str(order.index(second) + 1)
        command = self.choose(["--project", str(first.root)], "p", "99", pick, "g")
        self.assertEqual(command, ["progress", "--project", str(second.root)])
        self.assertEqual(self.choose(["start"], pick), ["start", "--project", str(second.root)])
        self.assertFalse(self.shell.ran("docker compose"))

    def test_incident_commands_target_only_the_selected_working_copy(self):
        incident = self.register("repair", "incidents/02")
        for choice, action in (("r", "reproduce"), ("hint", "hint"), ("x", "stop")):
            self.assertEqual(self.choose(["--project", str(incident.root)], choice),
                             [action, "--project", str(incident.root)])
        social = self.register("app", "social/01")
        self.assertEqual(self.choose(["--project", str(social.root)], "r", "progress"),
                         ["progress", "--project", str(social.root)])

    def test_new_copy_does_not_reuse_default_directory(self):
        self.register("social", "social/03")
        command = self.choose([], "n", "social", "")
        self.assertEqual(command, ["start", labs.find("social/01").id, "--dir", str(self.base / "social-2")])
        self.assertFalse((self.base / "social-2").exists())

    def test_quit_and_eof_do_not_create_a_project(self):
        for answers in [("q",), ("n", "q"), ("n", "social", EOFError())]:
            with self.assertRaises(EOFError):
                self.choose([], *answers)
        self.assertFalse((self.base / "social").exists())
        self.assertFalse(self.shell.ran("docker compose"))

    def test_scripts_and_explicit_commands_never_open_the_menu(self):
        self.assertIsNone(self.choose(["start", "social/02"]))
        self.assertIsNone(self.choose(["projects"]))
        self.replace(sys.stdout, "isatty", lambda: False)
        self.assertIsNone(self.choose([]))
        self.assertIsNone(self.choose(["start"]))


class Progress(RunnerCase):
    def setUp(self):
        super().setUp()
        self.solutions.mkdir()
        self.replace(config, "PROJECT_ROOT", self.solutions)
        self.lab = labs.find("incidents/02")
        state.remember("lab", self.lab.id)

    def test_history_reports_first_failure_and_best_without_docker(self):
        for count in (len(self.lab.steps), 1):
            with state.attempt(self.lab) as result:
                result["passed"] = count
        progress.show(None)
        text = self.printed()
        self.assertIn("Last 1/4 · best 4/4", text)
        self.assertIn("step 2 · Everyone at once", text)
        self.assertIn("failed · crowd", text)
        self.assertIn("2 total", text)
        self.assertFalse(self.shell.commands)

    def test_modified_and_deleted_files_require_a_new_check(self):
        code = self.solutions / "main.py"
        code.write_text("initial")
        with state.attempt(self.lab) as result:
            result["passed"] = len(self.lab.steps)
        stamp = state.recall(f"files-{self.lab.id}")
        (self.solutions / ".git").mkdir()
        (self.solutions / ".git/index").touch()
        self.assertEqual(stamp, state.worktree_stamp(self.solutions))
        code.write_text("a new change")
        self.assertNotEqual(stamp, state.worktree_stamp(self.solutions))
        code.unlink()
        progress.show(None)
        self.assertIn("Files changed", self.printed())
        self.assertIn("poly check --project", self.printed())
        self.assertNotIn("poly solve", self.printed())

    def test_interrupted_check_does_not_invent_a_failure(self):
        with self.assertRaises(KeyboardInterrupt), state.attempt(self.lab):
            raise KeyboardInterrupt
        progress.show(None)
        self.assertIn("interrupted", self.printed())
        self.assertNotIn("Last failure", self.printed())

    def test_progress_of_another_stage_keeps_the_current_one(self):
        first, second = labs.find("social/01"), labs.find("social/02")
        state.remember("lab", first.id)
        progress.show(second.id)
        self.assertIn("start " + second.id, self.printed())
        self.assertIn("› 01-profiles", self.printed())
        self.assertEqual(state.recall("lab"), first.id)
        self.assertFalse(self.shell.commands)

    def test_stopped_project_suggests_start(self):
        state.remember("lifecycle", "stopped")
        progress.show(None)
        self.assertIn("poly start --project", self.printed())

    def test_incident_database_is_the_application_database(self):
        self.shell.up.add("postgres")
        self.assertTrue(infra.address(services.ALL["postgres"]).endswith("/incident_02"))
        infra.db_shell()
        self.assertTrue(self.shell.ran("psql -U polygon -d incident_02"))
        with self.assertRaisesRegex(PolyError, "app reset"):
            infra.db_reset()
        self.assertFalse(self.shell.ran("DROP DATABASE"))
