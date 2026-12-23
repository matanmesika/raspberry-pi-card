import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).parent


def load(tmp: Path):
    os.environ["HA_CONFIG_DIR"] = str(tmp / "config")
    os.environ["HA_MEDIA_DIR"] = str(tmp / "media")
    os.environ["HA_SHARE_DIR"] = str(tmp / "share")
    os.environ["HA_SSL_DIR"] = str(tmp / "ssl")
    os.environ["HA_BACKUP_DIR"] = str(tmp / "backup")
    os.environ.pop("SUPERVISOR_SOCKET", None)
    spec = importlib.util.spec_from_file_location("rpm", HERE.parent / "dist" / "raspberry_pi_maintenance.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def old(path: Path, days: float) -> Path:
    t = time.time() - days * 86400
    os.utime(path, (t, t))
    return path


def write(path: Path, text: str = "x", days: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return old(path, days) if days is not None else path


@pytest.fixture
def ha(tmp_path):
    c = tmp_path / "config"
    write(c / "configuration.yaml", "homeassistant:\nlogger:\n")
    write(c / ".storage/core.config_entries", json.dumps({"data": {"entries": [{"domain": "used_one"}]}}))
    write(c / ".storage/lovelace_resources", json.dumps({"data": {"items": [{"url": "/local/mine.js"}, {"url": "/local/gone.js"}]}}))
    write(c / ".storage/lovelace_dashboards", json.dumps({"data": {"items": [{"id": "dash_a"}]}}))
    write(c / ".storage/lovelace.dash_a", "{}")
    write(c / ".storage/lovelace.dash_deleted", "{}")
    write(c / "custom_components/used_one/__init__.py")
    write(c / "custom_components/orphan/__init__.py")
    write(c / "www/mine.js")
    write(c / "www/stray-card-pr29.js")
    write(c / "home-assistant_v2.db", "db")
    write(c / "home-assistant.log", "\n".join([
        "2026-12-22 16:00:08.794 ERROR (MainThread) [homeassistant.components.automation.boiler] Rate limit exceeded sending notification to Matan's iPhone",
        "2026-12-22 16:00:09.000 ERROR (MainThread) [custom_components.tuya_lock_bridge] 401 Unauthorized",
        "2026-12-22 16:00:10.000 ERROR (MainThread) [custom_components.tuya_lock_bridge] 401 Unauthorized",
        "2026-12-22 16:00:11.000 WARNING (MainThread) [go2rtc] EOF",
    ]))
    write(c / "home-assistant.log.fault", "crash", days=10)
    write(c / "home-assistant_v2.db.corrupt.2026-12-01", "x" * 50)
    write(c / "scripts.yaml.bak", "old", days=10)
    write(c / "automations.yaml.bak", "fresh", days=1)
    write(c / "packages/.DS_Store", "x", days=3)
    (c / "empty_dir").mkdir()
    write(c / "tts/abc.mp3", "a", days=40)
    write(c / "tts/new.mp3", "a", days=2)
    write(tmp_path / "media/cam/clip.mp4", "", days=1)
    write(tmp_path / "media/cam/big.mp4", "v" * 20000, days=3)
    return load(tmp_path), c, tmp_path


def paths(items):
    return {i["path"] for i in items}


def test_scan_finds_junk_and_keeps_system_files(ha):
    mod, c, _ = ha
    out = mod.scan(dict(mod.DEFAULTS))
    d, r = paths(out["delete"]), paths(out["needs_action"])
    assert "custom_components/orphan" in d and "custom_components/used_one" not in d
    assert {"home-assistant.log.fault", "home-assistant_v2.db.corrupt.2026-12-01", "scripts.yaml.bak",
            "packages/.DS_Store", "empty_dir", "tts/abc.mp3"} <= d
    assert "automations.yaml.bak" not in d and "tts/new.mp3" not in d
    assert "home-assistant_v2.db" not in d and "home-assistant.log" not in d
    assert any(p.endswith("media/cam/clip.mp4") for p in d) and not any(p.endswith("big.mp4") for p in d)
    assert {"/local/gone.js", ".storage/lovelace.dash_deleted", "www/stray-card-pr29.js"} <= r
    assert "www/mine.js" not in r and ".storage/lovelace.dash_a" not in r
    assert (c / "raspberry_pi_card/last_scan.json").is_file()
    assert not (c / "www/raspberry_pi_card").exists()


def test_scan_reads_log_problems(ha):
    mod, _, _ = ha
    log = mod.scan(dict(mod.DEFAULTS))["log"]
    assert log["rate_limited"] == 1
    assert log["errors"][0] == {"source": "tuya_lock_bridge", "count": 2, "before": 0, "last": "401 Unauthorized"}


def test_clean_selected_ids_only_and_rechecks(ha):
    mod, c, _ = ha
    O = dict(mod.DEFAULTS)
    out = mod.scan(O)
    item = next(i for i in out["delete"] if i["path"] == "scripts.yaml.bak")
    res = mod.clean([item["id"]], O)
    assert res["deleted"] == ["scripts.yaml.bak"] and not (c / "scripts.yaml.bak").exists()
    assert (c / "custom_components/orphan").exists()
    # an item that no longer qualifies is not deleted
    mod.scan(O)
    write(c / "custom_components/orphan/__init__.py")
    entries = {"data": {"entries": [{"domain": "used_one"}, {"domain": "orphan"}]}}
    write(c / ".storage/core.config_entries", json.dumps(entries))
    res = mod.clean([], O)
    assert "custom_components/orphan" not in res["deleted"] and (c / "custom_components/orphan").exists()


def test_clean_rejects_bad_ids(ha):
    mod, _, _ = ha
    mod.scan(dict(mod.DEFAULTS))
    assert mod.clean(["../../etc"], dict(mod.DEFAULTS))["deleted"] == []


def test_ignore_list(ha):
    mod, c, _ = ha
    write(c / "raspberry_pi_card/ignore.txt", "# mine\nscripts.yaml.bak\n")
    assert "scripts.yaml.bak" not in paths(mod.scan(dict(mod.DEFAULTS))["delete"])


def test_clips_and_tuya(ha):
    mod, c, tmp = ha
    assert mod.clips({"hours": 48})["count"] == 0  # no folder chosen: nothing is deleted
    assert mod.clips({"hours": 48, "folders": "../etc,missing"})["count"] == 0
    r = mod.clips({"hours": 48, "folders": "cam"})
    assert r["count"] == 1 and not (tmp / "media/cam/big.mp4").exists()
    write(c / ".storage/core.config_entries", json.dumps({"data": {"entries": [
        {"domain": "tuya_local", "entry_id": "e1", "title": "Heater", "data": {"type": "my_heater"}}]}}))
    write(c / "custom_components/tuya_local/devices/other.yaml")
    write(c / "tuya_local_custom/my_heater.yaml", "name: h")
    assert [x["path"] for x in mod.scan(dict(mod.DEFAULTS))["needs_action"] if x["kind"] == "tuya"] == ["tuya_local: Heater"]
    t = mod.tuya({}, [])
    assert t["tuya"] == ["my_heater.yaml"] and t["entries"] == ["e1"] and t["missing"] == []
    assert (c / "custom_components/tuya_local/devices/my_heater.yaml").is_file()


def test_cli_prints_json(ha, capsys):
    mod, _, _ = ha
    assert mod.main(["scan", "--backup-days", "0"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["version"] == mod.VERSION and "automations.yaml.bak" in {i["path"] for i in out["delete"]}
    assert mod.main(["scan", "--rm", "1"]) == 2
    assert mod.main(["scan", "--backup-days", "-1"]) == 2
    assert mod.main(["bogus"]) == 2


def test_ranges_change_what_qualifies(ha):
    mod, _, _ = ha
    o = dict(mod.DEFAULTS, backup_days=30, tts_days=60, large_mb=0.00001)
    out = mod.scan(o)
    assert "scripts.yaml.bak" not in paths(out["delete"]) and "tts/abc.mp3" not in paths(out["delete"])
    assert any(i["kind"] == "large" for i in out["needs_action"])


def test_plant_test_files_are_found_and_cleaned(ha):
    mod, c, tmp = ha
    (tmp / "share").mkdir(exist_ok=True)
    made = mod.plant_test()["created"]
    assert len(made) >= 14
    out = mod.scan(dict(mod.DEFAULTS))
    d, r = paths(out["delete"]), paths(out["needs_action"])
    found = {p for p in d | r if "rpi_card_test" in p}
    assert len(found) >= 12, sorted(found)
    assert "www/rpi_card_test-stray.js" in r
    ids = [i["id"] for i in out["delete"] if "rpi_card_test" in i["path"]]
    res = mod.clean(ids, dict(mod.DEFAULTS))
    assert res["count"] >= len(ids) and res["errors"] == 0
    assert (c / "scripts.yaml.bak").exists()  # only the picked items
    left = {p for p in paths(mod.scan(dict(mod.DEFAULTS))["delete"]) if "rpi_card_test" in p}
    assert not left, left


def test_recently_deleted_move_restore_purge(ha):
    mod, c, tmp = ha
    O = dict(mod.DEFAULTS)
    out = mod.scan(O)
    ids = {i["path"]: i["id"] for i in out["delete"]}
    r = mod.clean([ids["scripts.yaml.bak"], ids["packages/.DS_Store"]], O)
    assert r["held"] and r["count"] == 2 and not (c / "scripts.yaml.bak").exists()
    view = mod.scan(O)["recently_deleted"]
    assert view["count"] == 2 and all(i["left"] > 13 for i in view["items"])
    assert not any("quarantine" in p for p in paths(mod.scan(O)["delete"]))  # the restore folder is never scanned
    q = {i["path"]: i["id"] for i in view["items"]}
    # restore one; the other is restored with a conflict when something new is there
    assert mod.restore([q["scripts.yaml.bak"]])["restored"] == ["scripts.yaml.bak"] and (c / "scripts.yaml.bak").exists()
    (c / "packages").mkdir(exist_ok=True)
    (c / "packages/.DS_Store").write_text("new")
    res = mod.restore(["all"])
    assert res["count"] == 0 and "not overwritten" in res["message"] and (c / "packages/.DS_Store").read_text() == "new"
    # purge only what is older than keep_days, then everything
    assert mod.purge([], dict(O, keep_days=14), expired=True)["count"] == 0
    assert mod.purge([], dict(O, keep_days=0), expired=True)["count"] == 1
    assert mod._quarantine_view(O)["count"] == 0
    assert not any((c / "raspberry_pi_card/quarantine").rglob("*.DS_Store"))


def test_keep_days_zero_deletes_right_away(ha):
    mod, c, tmp = ha
    O = dict(mod.DEFAULTS, keep_days=0)
    out = mod.scan(O)
    r = mod.clean([i["id"] for i in out["delete"] if i["path"] == "scripts.yaml.bak"], O)
    assert not r["held"] and not (c / "scripts.yaml.bak").exists() and mod._quarantine_view(O)["count"] == 0


def test_media_items_stay_on_their_own_place(ha):
    mod, c, tmp = ha
    O = dict(mod.DEFAULTS)
    out = mod.scan(O)
    vid = next(i for i in out["delete"] if i["path"].endswith("clip.mp4"))
    mod.clean([vid["id"]], O)
    assert (tmp / "media/.rpi_card_quarantine").is_dir() and not (c / "raspberry_pi_card/quarantine").exists()
    assert mod.restore(["all"])["count"] == 1 and (tmp / "media/cam/clip.mp4").exists()


def test_whole_system_walked_protected_only_looked_at(ha):
    mod, c, tmp = ha
    # junk inside folders the old scan skipped
    write(c / "themes/dark.yaml.bak", "x", days=30)
    write(c / "blueprints/automation/me/motion copy.yaml", "x", days=30)
    write(c / "image/old.tmp", "x", days=3)
    # protected places: never offered for deletion, even with junk-looking names
    write(c / ".storage/core.restore_state.bak", "x", days=30)
    write(c / "deps/pkg/thing.orig", "x", days=30)
    write(c / "custom_components/used_one/manifest.json.bak", "x", days=30)
    write(c / "tuya_local_custom/heater.yaml.bak", "x", days=30)
    write(c / "zigbee2mqtt/coordinator_backup.json", "x", days=30)
    (c / "themes").mkdir(exist_ok=True)
    d = paths(mod.scan(dict(mod.DEFAULTS))["delete"])
    assert {"themes/dark.yaml.bak", "blueprints/automation/me/motion copy.yaml"} <= d
    assert "image/old.tmp" not in d  # Home Assistant's uploaded images: only looked at
    assert not any(p.startswith((".storage", "deps", "custom_components/used_one", "tuya_local_custom", "zigbee2mqtt")) for p in d)
    cov = mod.coverage()
    conf = next(r for r in cov["roots"] if r["path"] == str(c))
    prot = {p["path"]: p["why"] for p in conf["protected"]}
    assert prot[".storage"] == "Home Assistant's own data" and "deps" in prot and "zigbee2mqtt" in prot
    assert conf["files"] >= 20 and cov["files"] >= conf["files"]
    assert str(tmp / "ssl") in cov["not_reached"]


def test_large_files_reported_even_in_protected(ha):
    mod, c, tmp = ha
    write(c / "deps/big.bin", "x" * 3000)
    r = mod.scan(dict(mod.DEFAULTS, large_mb=0.001))["needs_action"]
    assert any(i["path"] == "deps/big.bin" and "Python packages" in i["why"] for i in r)


def test_empty_folder_items_survive_tidy_and_restore(ha):
    mod, c, tmp = ha
    O = dict(mod.DEFAULTS)
    out = mod.scan(O)
    ids = {i["path"]: i["id"] for i in out["delete"]}
    mod.clean([ids["empty_dir"]], O)
    mod.clean([ids["scripts.yaml.bak"]], O)
    view = mod._quarantine_view(O)
    assert view["count"] == 2
    q = {i["path"]: i["id"] for i in view["items"]}
    mod.restore([q["scripts.yaml.bak"]])  # tidying after a restore must keep the empty-folder item
    assert mod._quarantine_view(O)["count"] == 1
    assert mod.restore([q["empty_dir"]])["count"] == 1 and (c / "empty_dir").is_dir()


def test_old_backup_folders_and_foreign_quarantine(ha):
    mod, c, tmp = ha
    old = c / "Costume Dashboard/Backups/Boiler fix 20261101"
    write(old / "dash.json", "x", days=30)
    write(old / ".hidden/x.json", "x", days=30)
    write(c / "Costume Dashboard/Backups/Fresh 20261221/dash.json", "x", days=1)
    write(c / "packages/old_backup/x.yaml", "x", days=30)
    write(tmp / "media/.someone_quarantine/a.mp4", "x" * 20000, days=3)
    out = mod.scan(dict(mod.DEFAULTS))
    d, r = paths(out["delete"]), paths(out["needs_action"])
    assert "Costume Dashboard/Backups/Boiler fix 20261101" in d
    assert not any("Fresh 20261221" in p for p in d)
    assert "packages/old_backup" in d
    assert not any(p.startswith("Costume Dashboard/Backups/Boiler fix 20261101/") for p in d)  # the folder, once
    assert any(p.endswith(".someone_quarantine") for p in r)
    cov = mod.coverage()
    conf = next(x for x in cov["roots"] if x["path"] == str(c))
    prot = {p["path"]: p["why"] for p in conf["protected"]}
    assert prot.get("tuya_local_custom", "your Tuya Local device configs") == "your Tuya Local device configs"


def test_clips_in_media_itself(ha):
    mod, c, tmp = ha
    m = tmp / "media"
    write(m / "baby_cry_1.mp4", "v", days=3)
    write(m / "front_door_2.mp4", "v", days=0)
    write(m / "wifi_qr/home.png", "p", days=30)
    write(m / ".rpi_card_quarantine/x/old.mp4", "v", days=30)
    out = mod.clips({"hours": 24, "folders": "."})
    assert out["count"] >= 1 and "/media" in out["message"]
    assert not (m / "baby_cry_1.mp4").exists()
    assert (m / "front_door_2.mp4").exists() and (m / "wifi_qr/home.png").exists()
    assert (m / ".rpi_card_quarantine/x/old.mp4").exists()
    assert mod.clips({"hours": 24, "folders": "../etc"})["count"] == 0


def test_core_files_and_user_protected_folders(ha):
    mod, c, tmp = ha
    for n in ("secrets.yaml", ".HA_VERSION", ".uuid", "zigbee.db", "zigbee.db-wal", "ip_bans.yaml", "html5_push_registrations.conf"):
        write(c / n, "x", days=60)
    write(c / "image/abc/original", "x" * 10, days=60)
    write(c / "image/abc/old.bak", "x", days=60)
    write(c / "My Stuff/notes.yaml.bak", "x", days=60)
    write(c / "My Stuff/empty/.keep", "", days=60)
    out = mod.scan(dict(mod.DEFAULTS))
    d = paths(out["delete"])
    assert "My Stuff/notes.yaml.bak" in d and "image/abc/old.bak" not in d
    for n in ("secrets.yaml", ".HA_VERSION", ".uuid", "zigbee.db", "zigbee.db-wal", "ip_bans.yaml", "html5_push_registrations.conf"):
        assert n not in d
    o, _ = mod._opts(["--protect", "My%20Stuff"])
    d = paths(mod.scan(o)["delete"])
    assert not any(p.startswith("My Stuff") for p in d)
    cov = mod.coverage()
    conf = next(x for x in cov["roots"] if x["path"] == str(c))
    assert any(p["path"] == "My Stuff" for p in conf["protected"])


def test_plant_test_full_cycle(ha):
    mod, c, tmp = ha
    mod.plant_test()
    out = mod.scan(dict(mod.DEFAULTS))
    d, r = paths(out["delete"]), paths(out["needs_action"])
    assert "rpi_card_test.conf" not in d and not any(p.startswith("image/") for p in d)
    assert any(p.endswith("Backups/dashboard 20261101") for p in d)
    assert any(".rpi_card_test_trash" in p for p in r)
    clips = mod.clips({"hours": 24, "folders": "."})
    assert clips["count"] >= 2 and not (tmp / "media/rpi_card_test_camera_old.mp4").exists()
    assert (tmp / "media/rpi_card_test_camera_new.mp4").exists()
    out = mod.scan(dict(mod.DEFAULTS))  # the script scans after the videos step
    ids = [i["id"] for i in out["needs_action"] if i["kind"] in ("www", "hidden")]
    res = mod.clean(["all"], dict(mod.DEFAULTS))
    assert res["count"] == len(out["delete"])
    res2 = mod.clean(ids, dict(mod.DEFAULTS))
    assert res2["count"] == len(ids)
    after = mod.scan(dict(mod.DEFAULTS))
    assert not after["delete"] and not [i for i in after["needs_action"] if i["kind"] in ("www", "hidden")]
    assert after["recently_deleted"]["count"] == res["count"] + res2["count"]
