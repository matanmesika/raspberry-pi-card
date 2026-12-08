"""Tests for helpers/leftover_cleanup.py on a throwaway folder tree (no Home Assistant needed)."""

import importlib.util
import json
import os
import pathlib
import tempfile
import time
import unittest

HELPER = pathlib.Path(__file__).resolve().parent.parent / "helpers" / "leftover_cleanup.py"
APPS = {
    "/store/addons": {"addons": [{"slug": "ccab4aaf_frigate", "name": "Frigate"}, {"slug": "45df7312_zigbee2mqtt", "name": "Zigbee2MQTT"}]},
    "/addons": {"addons": [{"slug": "45df7312_zigbee2mqtt", "name": "Zigbee2MQTT"}]},
}


def touch(path: pathlib.Path, text: str = "x", days: float = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if days:
        old = time.time() - days * 86400
        os.utime(path, (old, old))


class LeftoverScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.config, self.media, self.share = root / "config", root / "media", root / "share"
        for d in (self.config / ".storage", self.config / "scripts", self.media, self.share):
            d.mkdir(parents=True)
        os.environ.update(HA_CONFIG_DIR=str(self.config), HA_MEDIA_DIR=str(self.media), HA_SHARE_DIR=str(self.share))
        spec = importlib.util.spec_from_file_location("leftover_cleanup", HELPER)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m._supervisor = APPS.get

    def tearDown(self):
        self.tmp.cleanup()

    def found(self):
        return {i["path"]: i["kind"] for i in self.m.scan()["delete"]}

    def test_whole_system(self):
        touch(self.media / "frigate" / "clips" / "a.mp4")         # app no longer installed
        touch(self.share / "zigbee2mqtt" / "configuration.yaml")  # app still installed
        touch(self.share / "my_notes" / "list.txt")               # a folder of your own
        touch(self.media / "failed.mp4", "", days=1)              # empty recording
        touch(self.media / "header_only.mp4", "h" * 300, days=1)  # a few bytes, no picture
        touch(self.media / "recording_now.mp4", "")               # may still be recording
        touch(self.media / "ok.mp4", "v" * 20000, days=1)       # a real clip
        touch(self.share / "old" / "settings.yaml.bak", days=9)
        touch(self.share / "new.bak", days=1)
        touch(self.config / "configuration.yaml.bak-20260101", days=30)
        (self.media / "empty_dir").mkdir()
        touch(self.config / "only_hidden" / ".git" / "HEAD")      # not empty: hidden files count
        f = self.found()
        self.assertEqual(f.get(str(self.media / "frigate")), "app")
        self.assertEqual(f.get(str(self.media / "failed.mp4")), "video")
        self.assertEqual(f.get(str(self.media / "header_only.mp4")), "video")
        self.assertEqual(f.get(str(self.share / "old" / "settings.yaml.bak")), "backup")
        self.assertEqual(f.get("configuration.yaml.bak-20260101"), "backup")
        self.assertEqual(f.get(str(self.media / "empty_dir")), "folder")
        for kept in (self.share / "zigbee2mqtt", self.share / "my_notes", self.media / "recording_now.mp4",
                     self.media / "ok.mp4", self.share / "new.bak"):
            self.assertNotIn(str(kept), f, kept)
        self.assertNotIn("only_hidden", f)
        self.assertNotIn("scripts", f)

    def test_every_backup_name_and_junk_file(self):
        backups = ["123.bak ", "x.yaml.bak-20261207", "dashboard_backup.yaml", "a.orig.js.bak", "automations.yaml~",
                   "x (copy).yaml", "x - Copy.yaml", "scripts.yaml.backup.2", "solar_ids_before_fix.json", "x.old", "x.prev"]
        for n in backups:
            touch(self.config / n, days=8)
        touch(self.config / "scripts" / "old_run.py.bak", days=8)          # in a sub-folder of /config too
        touch(self.config / "custom_components" / "x" / "const.py.orig", days=30)  # system folders: never
        touch(self.config / "www" / "img.bak", days=30)
        touch(self.config / "zigbee2mqtt" / "coordinator_backup.json", days=30)   # an app's own files: never
        touch(self.config / "zigbee2mqtt" / "configuration.yaml.onboarding.bak", days=30)
        touch(self.config / "esphome" / "node.yaml.bak", days=30)                # known app folder, even without the Supervisor list
        touch(self.share / "zigbee2mqtt" / "state.json.bak", days=30)
        (self.config / "zigbee2mqtt" / "log").mkdir()                        # an app's empty folder stays too
        touch(self.config / "fresh.bak", days=2)                           # a fresh backup stays
        for n in (".DS_Store", "Thumbs.db", "._photo.jpg", "x.swp", "dl.part"):
            touch(self.share / n, days=2)
        touch(self.share / "now.tmp")                                     # junk younger than a day stays
        for n in ("configuration.yaml", "custom_backup_helper.py", "my_old_notes.txt", "copyright.txt", "bakery.png"):
            touch(self.config / n, days=30)
        f = self.found()
        for n in backups:
            self.assertEqual(f.get(n), "backup", n)
        self.assertEqual(f.get("scripts/old_run.py.bak"), "backup")
        for n in (".DS_Store", "Thumbs.db", "._photo.jpg", "x.swp", "dl.part"):
            self.assertEqual(f.get(str(self.share / n)), "junk", n)
        for n in ("zigbee2mqtt/coordinator_backup.json", "zigbee2mqtt/configuration.yaml.onboarding.bak",
                  "esphome/node.yaml.bak", str(self.share / "zigbee2mqtt" / "state.json.bak"), "zigbee2mqtt/log",
                  "custom_components/x/const.py.orig", "www/img.bak", "fresh.bak", "configuration.yaml",
                  "custom_backup_helper.py", "my_old_notes.txt", "copyright.txt", "bakery.png"):
            self.assertNotIn(n, f, n)
        self.assertNotIn(str(self.share / "now.tmp"), f)

    def test_without_supervisor_no_app_is_guessed(self):
        self.m._supervisor = lambda path: None
        touch(self.media / "frigate" / "a.mp4")
        self.assertNotIn(str(self.media / "frigate"), self.found())

    def test_clean_deletes_only_what_still_qualifies_and_respects_ignore(self):
        touch(self.media / "frigate" / "a.mp4")
        touch(self.share / "keep.bak", days=9)
        (self.config / "scripts" / "leftover_cleanup_ignore.txt").write_text(str(self.share / "keep.bak") + "\n")
        self.m.scan()
        r = self.m.clean()
        self.assertEqual(r["deleted"], [str(self.media / "frigate")])
        self.assertFalse((self.media / "frigate").exists())
        self.assertTrue((self.share / "keep.bak").exists())

    def test_output_is_json(self):
        import contextlib
        import io
        import sys
        buf = io.StringIO()
        sys.argv = ["x", "scan"]
        with contextlib.redirect_stdout(buf):
            self.m.main()
        self.assertIn("count", json.loads(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
