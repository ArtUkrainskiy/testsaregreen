"""The site's catalog follows the same lab definitions as ./poly labs."""
import json
from pathlib import Path

from support import RunnerCase, config

from runner import labs
from tools import site_catalog


def records():
    return json.loads(site_catalog.render().split("const catalog = ", 1)[1].rstrip(";\n"))


class SiteCatalog(RunnerCase):
    def test_static_catalog_is_current(self):
        published = (config.ROOT / "site/catalog.js").read_text(encoding="utf-8")
        self.assertEqual(published, site_catalog.render(), "Refresh the catalog with python3 -m tools.site_catalog")

    def test_all_labs_are_discoverable(self):
        entries = records()
        self.assertEqual([item["id"] for item in entries], [lab.id for lab in labs.all_labs()])
        for item in entries:
            lab = labs.find(item["id"])
            self.assertEqual(item["steps"], len(lab.steps))
            self.assertEqual(item.get("incident", False), lab.is_incident)
            self.assertEqual(item.get("load", False), lab.load_script.is_file() and not lab.is_incident)

    def test_new_incident_and_track_need_no_site_metadata(self):
        self.replace(config, "TRACKS", self.poly)
        for name in ("incidents/05-timeout", "other/01-orders"):
            folder = self.poly / name
            folder.mkdir(parents=True)
            fields = "service: service\nreproduce: retries\n" if name.startswith("incidents/") else ""
            (folder / "lab.yaml").write_text(
                f"title: {Path(name).name}\n{fields}steps:\n"
                "  - id: test\n    title: Request\n    goal: Complete once.\n    tests: contract\n"
            )
        load = self.poly / "other/01-orders/load/stage2.js"
        load.parent.mkdir()
        load.touch()
        incident, lab = records()
        self.assertTrue(incident["incident"])
        self.assertEqual(incident["reproduce"], "retries")
        self.assertEqual(incident["goal"], "Complete once.")
        self.assertTrue(lab["load"])
        self.assertEqual(lab["id"], "other/01-orders")
        load.unlink()
        self.assertNotIn("load", records()[1])
