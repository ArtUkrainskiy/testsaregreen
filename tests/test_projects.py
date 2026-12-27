"""Isolated copies, concurrent launches and project selection without the user's Docker."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import GATEWAY_INCIDENT, LIKES, RunnerCase, config, services, state

from runner import docker, incident, k6, runs, workspace
from runner.commands import check, infra
from runner.errors import PolyError


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "poly home"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("POLY_")}
        self.env.update(POLY_HOME=str(self.home), DOCKER_HOST=f"unix://{self.root}/offline.sock")

    def call(self, *args, cwd=None, code=0):
        result = subprocess.run([config.ROOT / "poly", *args], cwd=cwd or self.root, env=self.env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def directory(self, root):
        return self.home / "projects" / (root / ".poly/id").read_text().strip()

    def test_concurrent_projects_have_no_shared_ports_or_current_lab(self):
        folders = [self.root / "social app", self.root / "counter"]
        procs = [subprocess.Popen([config.ROOT / "poly", "init", lab, "--dir", path], env=self.env,
                                  cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for lab, path in zip(["social", "incidents/02"], folders)]
        for proc in procs:
            out, err = proc.communicate(timeout=15)
            self.assertEqual(proc.returncode, 0, out + err)
        a, b = map(self.directory, folders)
        self.assertNotEqual(a, b)
        ports = [json.loads((d / "project.json").read_text())["ports"] for d in (a, b)]
        numbers = [n for entry in ports for n in entry.values()]
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertNotIn("hint-", (a / "state").read_text())
        self.assertIn("hint 1", self.call("hint", cwd=folders[1] / "tag"))
        self.assertIn("hint 2", self.call("hint", "--project", "counter", cwd=folders[0]))
        self.assertNotIn("hint-", (a / "state").read_text())
        self.assertIn("unknown", self.call("projects"))
        self.assertIn("no project here", self.call("stop", "--wipe", code=1))
        self.assertIn("another --project", self.call("check", "incidents/02", cwd=folders[0], code=1))
        self.assertIn("another --project", self.call("start", "social/03", cwd=folders[1], code=1))
        self.assertIn("another --project", self.call("import", "social/02", cwd=folders[1], code=1))

    def test_no_git_changes_and_no_template_overwrite(self):
        root = self.root / "ticket"
        self.call("init", "incidents/02", "--dir", root, "--remote", "git@example.invalid:me/demo.git")

        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), *args], env=self.env)
        self.assertEqual(git("remote", "get-url", "origin").strip(), b"git@example.invalid:me/demo.git")
        self.assertEqual(git("ls-files"), b"")
        self.assertTrue((root / "Dockerfile").exists())
        self.assertTrue((root / "contract" / "openapi.yaml").exists())
        self.assertTrue((root / "poly").is_symlink())
        git("add", "README.md")
        index = git("ls-files", "--stage")
        (root / "README.md").write_text("my notes")
        self.call("init", "incidents/02", "--dir", root)
        self.call("check", "-y", cwd=root, code=1)
        self.call("check", cwd=root, code=1)
        self.assertEqual(git("ls-files", "--stage"), index)
        self.assertEqual((root / "README.md").read_text(), "my notes")
        self.assertNotIn(b".poly/id", git("status", "--short"))

    def test_relocate_and_copy(self):
        first = self.root / "first"
        self.call("init", "incidents/02", "--dir", first)
        d = self.directory(first)
        self.call("hint", cwd=first)
        moved = first.rename(self.root / "moved")
        self.call("init", "--dir", moved)
        self.assertEqual(d, self.directory(moved))
        self.assertIn("hint 2", self.call("hint", cwd=moved))
        copy = self.root / "copy"
        shutil.copytree(moved, copy, symlinks=True)
        self.call("stop", cwd=copy, code=1)
        self.call("init", "--dir", copy)
        self.assertNotEqual(d, self.directory(copy))
        self.assertIn("hint 1", self.call("hint", cwd=copy))
        self.assertIn("hint 3", self.call("hint", cwd=moved))

    def test_broken_neighbor_does_not_block_reading_other_projects(self):
        good, bad = self.root / "good", self.root / "broken"
        for root in (good, bad):
            self.call("init", "social", "--dir", root)
        record = self.directory(bad) / "project.json"
        record.write_text(json.dumps({**json.loads(record.read_text()), "task": []}))
        self.assertIn("cannot read project record", self.call("projects"))
        record.write_text("{")
        self.assertIn("No checks yet", self.call("progress", cwd=good))
        self.assertIn("No checks yet", self.call("progress", "--project", "good"))
        listing = self.call("projects")
        self.assertIn("cannot read project record", listing)
        self.assertIn(str(good), listing)
        self.assertIn("cannot read project record", self.call("progress", cwd=bad, code=1))
        self.assertIn("cannot read project record", self.call("init", "social", "--dir", self.root / "new", code=1))
        self.assertFalse((self.root / "new").exists())

    def test_relative_launcher_repaired_on_a_deeper_move_without_replacing_a_custom_link(self):
        root = self.root / "first"
        self.call("init", "social", "--dir", root)
        marker = self.directory(root)
        (root / "poly").unlink()
        (root / "poly").symlink_to(os.path.relpath(config.ROOT / "poly", root))
        nested = self.root / "nested"
        nested.mkdir()
        moved = root.rename(nested / "moved")
        self.call("init", cwd=moved)
        self.assertEqual(self.directory(moved), marker)
        self.assertTrue((moved / "poly").samefile(config.ROOT / "poly"))
        (moved / "poly").unlink()
        (moved / "poly").symlink_to("my-custom-launcher")
        self.call("init", cwd=moved)
        self.assertEqual(os.readlink(moved / "poly"), "my-custom-launcher")

    def test_measurement_uses_the_selected_projects_postgres(self):
        project = self.root / "incident"
        self.call("init", "incidents/02", "--dir", project)
        stub = self.root / "docker"
        stub.write_text('#!/bin/sh\necho "$*" >> "$PWD/requests"\nexit 0\n')
        stub.chmod(0o755)
        script = config.ROOT / "tracks/incidents/02-wrong-counters/rollout/measure.sh"
        env = {**self.env, "PATH": str(self.root) + os.pathsep + self.env["PATH"]}
        result = subprocess.run([script, "1", "--project", project], cwd=self.root, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        commands = (self.root / "requests").read_text()
        self.assertIn("label=com.docker.compose.project=poly-" + self.directory(project).name, commands)
        self.assertNotIn("project=testsaregreen", commands)
        self.assertNotIn("exec ", commands)

    def test_unrelated_folder_and_nested_repo(self):
        folder = self.root / "existing"
        folder.mkdir()
        (folder / "notes").write_text("keep")
        self.assertIn("already contains", self.call("init", "incidents/01", "--dir", folder, code=1))
        self.assertFalse((folder / "poly.toml").exists())
        self.call("init", "social", cwd=folder)
        child = folder / "child"
        (child / ".git").mkdir(parents=True)
        self.assertIn("no project", self.call("db", "reset", cwd=child, code=1))
        self.assertEqual((folder / "notes").read_text(), "keep")

    def test_a_clone_and_missing_projects(self):
        first = self.root / "one" / "social"
        other = self.root / "two" / "social"
        self.call("init", "social", "--dir", first)
        other.mkdir(parents=True)
        shutil.copy(first / "poly.toml", other)
        self.call("init", cwd=other)
        self.assertNotEqual(self.directory(first), self.directory(other))
        self.assertIn("expected one", self.call("status", "--project", "social", code=1))
        self.assertIn("ambiguous", self.call("stop", "--wipe", "--project", "social", cwd=first.parent, code=1))
        self.assertIn("requires a name", self.call("stop", "--wipe", "--project", "", cwd=first, code=1))
        self.assertNotEqual(self.call("app", "url", cwd=first), self.call("app", "url", cwd=other))
        d = self.directory(first)
        shutil.rmtree(first)
        self.assertIn("missing", self.call("projects"))
        self.assertTrue((d / "state").is_file())

    def test_new_services_get_ports_without_changing_existing_bindings(self):
        root = self.root / "one"
        self.call("init", "social", "--dir", root)
        record = self.directory(root) / "project.json"
        data = json.loads(record.read_text())
        del data["ports"]["POLY_KAFKA_PORT"]
        record.write_text(json.dumps(data))
        self.call("app", "url", cwd=root)
        after = json.loads(record.read_text())["ports"]
        self.assertNotIn(after.pop("POLY_KAFKA_PORT"), data["ports"].values())
        self.assertEqual(after, data["ports"])

    def test_invalid_manifest_is_read_only(self):
        (self.root / "poly.toml").write_text('format = 1\nlab = "incidents/02"\nengine = "mysql"')
        self.assertIn("invalid", self.call("start", code=1))
        self.assertFalse(self.home.exists())


class ProjectResources(RunnerCase):
    def test_all_names_follow_the_working_copy(self):
        self.replace(config, "PROJECT_ROOT", self.solutions)
        self.replace(docker, "PROJECT", "poly-123")
        self.assertIn("poly-123", docker.compose(["postgres"], "config"))
        self.assertEqual(docker.project_filter(), "label=com.docker.compose.project=poly-123")
        for service in services.ALL.values():
            if service.volume:
                self.assertTrue(service.volume.startswith("poly-123-"))
        self.assertEqual(incident.code(GATEWAY_INCIDENT), self.solutions)
        self.assertEqual(incident.analyst(), "poly-123-analyst")
        self.assertEqual(incident.app_image(), "poly-123-app")
        self.assertEqual(incident.app_image(True), "poly-123-app-production")
        self.assertEqual(incident.container(2), "poly-123-app-2")
        self.assertEqual(k6.container(), "poly-123-k6")
        k6.remove()
        self.assertTrue(self.shell.ran("docker rm -f poly-123-k6"))

    def test_unexpected_volume_loss_or_name_collision_stops_compose(self):
        self.replace(config, "PROJECT_ROOT", self.solutions)
        self.replace(docker, "PROJECT", "poly-123")
        engine = services.ALL["postgres"]
        services.launch(engine)
        self.shell.commands.clear()
        self.shell.on("volume ls", out="")
        with self.assertRaisesRegex(PolyError, "missing Docker volume"):
            services.launch(engine)
        self.shell.on("name=^poly-123-", out="poly-123-pg-data\n")
        with self.assertRaisesRegex(PolyError, "cannot confirm"):
            services.stop_all(True)
        self.assertFalse(self.shell.ran("docker compose"))

    def test_resets_refuse_a_foreign_queue(self):
        self.shell.up.add("redpanda")
        self.shell.on("docker volume ls", out="other-redpanda-data\n")
        with self.assertRaisesRegex(PolyError, "cannot confirm"):
            infra.broker_reset(services.QUEUE)
        self.assertFalse(self.shell.ran("volume rm"))

    def test_other_projects_cannot_be_report_targets(self):
        folder = self.poly.parent / "foreign"
        folder.mkdir()
        (folder / "meta.json").write_text("{}")
        with self.assertRaises(PolyError):
            runs.find(str(folder))

    def test_last_failure_preserves_achievement_and_attempts(self):
        lab = LIKES
        with patch.object(check, "_walk", return_value=check.Progress(len(lab.steps))):
            self.assertTrue(check.check_lab(lab, False))
        with patch.object(check, "_walk", side_effect=PolyError("error")), self.assertRaises(PolyError):
            check.check_lab(lab, False)
        self.assertEqual(state.recall("attempt-" + lab.id), "error")
        self.assertEqual(state.recall("best-" + lab.id), f"{len(lab.steps)}/{len(lab.steps)}")
        self.assertEqual(len(list((self.poly / "checks" / lab.id).glob("*.json"))), 2)
        self.assertFalse(self.shell.ran("git "))

    def test_occupied_default_port_and_explicit_conflict(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(workspace, "_free", side_effect=lambda p: p != 15432):
            ports = workspace._ports({15433})
            self.assertEqual(ports["POLY_PG_PORT"], 15434)
            os.environ["POLY_PG_PORT"] = "15433"
            with self.assertRaisesRegex(PolyError, "reserved"):
                workspace._ports({15433})
