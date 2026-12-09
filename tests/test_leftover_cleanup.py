"""Tests for helpers/leftover_cleanup.py on a throwaway folder tree (no Home Assistant needed)."""

import importlib.util
import json
import os
import pathlib
import socketserver
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler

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


class _Handler(BaseHTTPRequestHandler):
    seen: list = []

    def _answer(self):
        _Handler.seen.append((self.command, self.path, self.headers.get("Authorization")))
        body = json.dumps({"result": "ok", "data": APPS.get(self.path, {})}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _answer

    def log_message(self, *args):
        pass


class _UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        request, _ = super().get_request()
        return request, ("local", 0)


class DeleteOne(unittest.TestCase):
    """The card can delete one found item: it writes its path to leftover_cleanup_only.txt, then runs clean."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.config = root / "config"
        for d in (self.config / ".storage", self.config / "scripts"):
            d.mkdir(parents=True)
        os.environ.update(HA_CONFIG_DIR=str(self.config), HA_MEDIA_DIR=str(root / "media"), HA_SHARE_DIR=str(root / "share"))
        spec = importlib.util.spec_from_file_location("leftover_cleanup_one", HELPER)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m._supervisor = APPS.get
        self.repaired = []
        self.m._repair_images = lambda: self.repaired.append(1) or "done"

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_the_picked_item_is_deleted(self):
        (self.config / "empty_a").mkdir()
        (self.config / "empty_b").mkdir()
        self.assertEqual({i["path"] for i in self.m.scan()["delete"]}, {"empty_a", "empty_b"})
        self.m.ONLY.write_text("empty_b\n")
        r = self.m.clean()
        self.assertEqual(r["deleted"], ["empty_b"])
        self.assertTrue((self.config / "empty_a").exists())
        self.assertFalse(self.m.ONLY.exists(), "the pick is used once")
        self.assertEqual(r["images"], "skipped")
        self.assertEqual(self.repaired, [])
        # A path that the scan did not find is never deleted, even when picked.
        (self.config / "keep.yaml").write_text("x")
        self.m.ONLY.write_text("keep.yaml\n")
        self.assertEqual(self.m.clean()["deleted"], [])
        self.assertTrue((self.config / "keep.yaml").exists())
        # Without a pick, everything found is deleted as before.
        self.assertEqual(self.m.clean()["deleted"], ["empty_a"])


class SupervisorSocket(unittest.TestCase):
    """The Supervisor is called over its Unix socket without a token (the token over TCP ends in HA 2027.6)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sock = os.path.join(self.tmp.name, "supervisor.sock")
        self.server = _UnixServer(self.sock, _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        _Handler.seen = []
        os.environ["SUPERVISOR_SOCKET"] = self.sock
        os.environ["SUPERVISOR_TOKEN"] = "must-not-be-used"
        spec = importlib.util.spec_from_file_location("leftover_cleanup_socket", HELPER)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        os.environ.pop("SUPERVISOR_SOCKET", None)
        os.environ.pop("SUPERVISOR_TOKEN", None)
        self.tmp.cleanup()

    def test_reads_and_repairs_over_the_socket_without_a_token(self):
        self.assertEqual(self.m._supervisor("/store/addons"), APPS["/store/addons"])
        self.assertEqual(self.m._repair_images(), "done")
        self.assertEqual(_Handler.seen, [("GET", "/store/addons", None), ("POST", "/supervisor/repair", None)])
        self.assertNotIn("SUPERVISOR_TOKEN", HELPER.read_text())
        self.assertNotIn("http://supervisor", HELPER.read_text())

    def test_without_the_socket_nothing_is_called(self):
        os.environ.pop("SUPERVISOR_SOCKET")
        self.assertIsNone(self.m._supervisor("/addons"))
        self.assertEqual(self.m._repair_images(), "skipped (no Supervisor access)")
        self.assertEqual(_Handler.seen, [])

    def test_a_dead_socket_is_no_supervisor(self):
        os.environ["SUPERVISOR_SOCKET"] = os.path.join(self.tmp.name, "missing.sock")
        self.assertIsNone(self.m._supervisor("/addons"))
        self.assertTrue(self.m._repair_images().startswith("failed ("))


if __name__ == "__main__":
    unittest.main()
