#!/usr/bin/env python3
"""Find and remove leftovers of removed integrations, cards and apps in Home Assistant.

  leftover_cleanup.py scan    find leftovers, save the list, print a JSON summary
  leftover_cleanup.py clean   delete what the last scan found (checked again first),
                              then let the Supervisor remove unused app images. When the card
                              wrote leftover_cleanup_only.txt, only the paths in it are deleted

It looks at every folder Home Assistant can reach: /config, /media and /share.
Only things that nothing uses are deleted:
  - custom_components/<domain> with no config entry, no YAML config and no HACS install
  - www/community/<folder> that is not a card installed through HACS
  - folders in /media and /share named after an app (add-on) that is no longer installed
    (an app the Supervisor knows of, so your own folders are never taken for one)
  - empty video files in /media (under 10 KB: a recording that failed), once they are 10 minutes old
  - empty folders under /config (outside system folders), /media and /share
  - old backup copies in any of their names (x.bak, x.bak-<date>, x_backup.yaml, x.orig,
    x.old, x.prev, x.save, x~, x_before_*, "x copy.yaml" ...) in /config, /media and /share,
    once they are 7 days old, so a fresh backup stays until you know the change works.
    The system folders of /config and the data folders of apps (zigbee2mqtt, esphome ...)
    are never searched: their files belong to Home Assistant and the apps
  - files nobody needs (.DS_Store, Thumbs.db, ._x, editor swap files, *.tmp, half downloads)
    once they are a day old
Reported only, never deleted:
  - integrations installed through HACS that have no config entry (uninstall them there)
  - dashboard resources whose /local/ file is missing (remove them in the dashboard resources)
Paths in leftover_cleanup_ignore.txt (one per line, relative to /config or absolute) are never touched.
Installed by the Raspberry Pi card.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import socket
import time
import sys
from pathlib import Path

CONFIG = Path(os.environ.get("HA_CONFIG_DIR", "/config"))
MEDIA = Path(os.environ.get("HA_MEDIA_DIR", "/media"))
SHARE = Path(os.environ.get("HA_SHARE_DIR", "/share"))
HERE = CONFIG / "scripts"
STATE = HERE / "leftover_cleanup_last.json"
IGNORE = HERE / "leftover_cleanup_ignore.txt"
# Written by the card to delete only some of the found items (one path per line, as the scan lists them); read once.
ONLY = HERE / "leftover_cleanup_only.txt"

# Folders under /config that HA or its apps manage; empty ones there are expected.
# Backup copies left next to the config (by you, an app or a card): deleted once they are this many days old.
BACKUP_DAYS = 7
# Every way a backup copy tends to be named (checked on the name with spaces trimmed, any letter case):
#   x.bak  x.bak1  x.yaml.bak-20261207  x.bak.json  x_backup.yaml  x-bkp  x.orig  x.orig.js  x.old  x.prev
#   x.save  x.sav  x.rej  x~  x_before_fix  x.yaml.20261207.bak  "x copy.yaml"  "x (copy).yaml"  "x - Copy.yaml"
BACKUP_NAME = re.compile(
    r"\.(bak|bk|bkp|bck|backup|orig|old|prev|save|sav|rej)\d*($|[. (~]|[-_]\d)"  # a backup "extension", anywhere
    r"|[_-](bak|bkp|bck|backup)\d*($|[. (]|[-_]\d)"                                 # x_backup.yaml, x-bak-1
    r"|_before_|~$"                                                            # x_before_fix, editor copies x~
    r"|( - |[ _(])copy\)?(\.[a-z0-9]+)?$",                                      # "x copy.yaml", "x (copy).yaml"
    re.IGNORECASE,
)
# Files nobody needs: what editors, other computers and downloads leave behind.
JUNK_NAME = re.compile(
    r"^(\.ds_store|thumbs\.db|desktop\.ini|\.directory)$|^\._.+"            # macOS / Windows / Linux desktop files
    r"|\.(swp|swo|swn|tmp|temp|part|partial|crdownload|download)$",           # editor swap, temp, half downloads
    re.IGNORECASE,
)
JUNK_DAYS = 1
# Files Home Assistant itself keeps and rotates: never touched.
SYSTEM_FILES = re.compile(r"^home-assistant(_v2\.db|\.log)", re.IGNORECASE)
# Video files under 10 KB hold no picture (a recording that failed). Younger ones may still be recording.
VIDEO_NAME = re.compile(r"\.(mp4|mkv|mov|avi|webm|ts)$", re.IGNORECASE)
EMPTY_VIDEO_BYTES = 10_000
EMPTY_VIDEO_MINUTES = 10

# Data folders of apps and add-ons: their files (coordinator_backup.json and the like) are the app's own and are
# never searched, whether or not the Supervisor can be asked which apps exist.
APP_DIRS = {"zigbee2mqtt", "esphome", "node_red", "nodered", "appdaemon", "matter_server", "music_assistant",
            "frigate", "mosquitto", "zwave_js", "zwavejs2mqtt", "openthread", "deconz", "influxdb", "grafana", "vscode"}

SYSTEM_DIRS = {".storage", ".cache", ".cloud", "deps", "tts", "blueprints", "custom_components", "www", "themes", "image", "backups"}


def _load(name: str) -> dict:
    path = CONFIG / ".storage" / name
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("data", {})
    except (OSError, ValueError):
        return {}


class _UnixConnection(http.client.HTTPConnection):
    """HTTP over the Supervisor's Unix socket."""

    def __init__(self, socket_path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _supervisor_request(method: str, path: str, timeout: float) -> tuple[int, bytes] | None:
    """Call the Supervisor API over its Unix socket, the way Home Assistant asks for since 2026.12 (no token:
    the socket is only reachable from inside the Home Assistant container). None when there is no Supervisor,
    e.g. outside Home Assistant OS, or on an older Home Assistant without the socket."""
    socket_path = os.environ.get("SUPERVISOR_SOCKET")
    if not socket_path:
        return None
    conn = _UnixConnection(socket_path, timeout)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _supervisor(path: str):
    """GET from the Supervisor API (None when it can't be reached)."""
    try:
        got = _supervisor_request("GET", path, 20)
        if got is None or got[0] != 200:
            return None
        return json.loads(got[1].decode("utf-8")).get("data")
    except Exception:  # noqa: BLE001 - no Supervisor: the app checks are skipped
        return None


def _keys(slug: str, name: str) -> set[str]:
    """Folder names an app may use: its slug, the slug without the repository prefix, its name."""
    keys = {_key(slug), _key(slug.split("_", 1)[-1]) if "_" in slug else _key(slug), _key(name)}
    return {k for k in keys if len(k) >= 4}


def _apps():
    """(keys of installed apps, keys of every app the Supervisor knows of), or None without the Supervisor."""
    store = _supervisor("/store/addons")
    installed = _supervisor("/addons")
    if store is None or installed is None:
        return None
    mine = set()
    for app in installed.get("addons", []):
        mine |= _keys(app.get("slug", ""), app.get("name", ""))
    known = set()
    for app in store.get("addons", []) if isinstance(store, dict) else store:
        known |= _keys(app.get("slug", ""), app.get("name", ""))
    return mine, known - mine


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _ignored() -> set[str]:
    try:
        lines = [line.strip().rstrip("/") for line in IGNORE.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    except OSError:
        return set()
    # Relative to /config ("custom_components/x") or absolute ("/media/x").
    return set(lines) | {line.lstrip("/") for line in lines}


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def _empty(path: Path) -> bool:
    """Really empty: hidden files and folders count too, so nothing hidden is ever deleted with it."""
    try:
        return not any(path.iterdir())
    except OSError:
        return False


def _old_copy(add, delete: list, f: Path, now: float) -> None:
    """A backup copy older than BACKUP_DAYS, or a junk file older than JUNK_DAYS, goes on the delete list."""
    name = f.name.strip()
    backup, junk = BACKUP_NAME.search(name), JUNK_NAME.search(name)
    if not (backup or junk):
        return
    try:
        days = (now - f.stat().st_mtime) / 86400
    except OSError:
        return
    if backup and days >= BACKUP_DAYS:
        add(delete, "backup", f, f"old backup copy ({int(days)} days old)")
    elif junk and not backup and days >= JUNK_DAYS:
        add(delete, "junk", f, "temporary or system file nobody needs")


def _yaml_domains() -> set[str]:
    """Top-level keys of configuration.yaml (YAML-configured integrations)."""
    try:
        text = (CONFIG / "configuration.yaml").read_text(encoding="utf-8")
    except OSError:
        return set()
    return {line.split(":", 1)[0].strip() for line in text.splitlines() if line and not line[0].isspace() and ":" in line and not line.startswith("#")}


def _hacs() -> tuple[set[str], set[str]]:
    """Installed HACS integrations (domains) and cards (www/community folder names)."""
    domains, cards = set(), set()
    for store in ("hacs.repositories", "marketplace.repositories"):
        for repo in _load(store).values():
            if not isinstance(repo, dict) or not repo.get("installed"):
                continue
            if repo.get("category") == "integration" and repo.get("domain"):
                domains.add(repo["domain"])
            elif repo.get("category") == "plugin":
                cards.add(repo.get("directory") or repo.get("full_name", "/").split("/")[-1])
    return domains, cards


def scan() -> dict:
    ignored = _ignored()
    entries = {e.get("domain") for e in _load("core.config_entries").get("entries", [])}
    yaml_domains = _yaml_domains()
    hacs_domains, hacs_cards = _hacs()
    delete: list[dict] = []
    report: list[dict] = []

    def add(target: list, kind: str, path: Path, why: str) -> None:
        rel = str(path.relative_to(CONFIG)) if path.is_relative_to(CONFIG) else str(path)
        if rel in ignored or str(path) in ignored:
            return
        target.append({"kind": kind, "path": rel, "why": why, "bytes": _size(path)})

    cc = CONFIG / "custom_components"
    if cc.is_dir():
        for d in sorted(p for p in cc.iterdir() if p.is_dir() and not p.name.startswith((".", "__"))):
            if d.name in entries or d.name in yaml_domains:
                continue
            if d.name in hacs_domains:
                add(report, "integration", d, "installed in HACS but not set up - uninstall it there")
            else:
                add(delete, "integration", d, "no integration uses it")

    community = CONFIG / "www" / "community"
    if community.is_dir() and hacs_cards:
        for d in sorted(p for p in community.iterdir() if p.is_dir()):
            if d.name not in hacs_cards:
                add(delete, "card", d, "not installed in HACS")

    for item in _load("lovelace_resources").get("items", []):
        url = str(item.get("url", "")).split("?")[0]
        if url.startswith("/local/") and not (CONFIG / "www" / url[len("/local/"):]).exists():
            report.append({"kind": "resource", "path": url, "why": "dashboard resource points to a missing file - remove it in Dashboards > Resources", "bytes": 0})

    # The apps' data folders are theirs: not searched for empty folders, backup copies or junk.
    apps = _apps()
    app_keys = APP_DIRS | (apps[0] | apps[1] if apps else set())
    for root, dirs, files in os.walk(CONFIG, topdown=True):
        rootp = Path(root)
        rel_parts = rootp.relative_to(CONFIG).parts
        if rootp == CONFIG:
            dirs[:] = [d for d in dirs if d not in SYSTEM_DIRS and not d.startswith(".") and _key(d) not in app_keys]
            continue
        dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
        if not dirs and not files and rel_parts and rootp != HERE and _empty(rootp):
            add(delete, "folder", rootp, "empty folder")
    # Old backup copies and junk files anywhere in /config outside the system folders (custom_components, www,
    # .storage, deps, blueprints, themes and the others are left alone).
    now = time.time()
    for dirpath, dirs, files in os.walk(CONFIG, topdown=True):
        here = Path(dirpath)
        dirs[:] = [d for d in dirs if not d.startswith((".", "__"))
                   and not (here == CONFIG and (d in SYSTEM_DIRS or _key(d) in app_keys))]
        for name in sorted(files):
            if SYSTEM_FILES.match(name.strip()):
                continue
            _old_copy(add, delete, here / name, now)
    # /media and /share: folders of apps that are gone, failed recordings, empty folders, old backup copies.
    # The folders of apps that are installed are the apps' own and are not searched.
    for root in (MEDIA, SHARE):
        if not root.is_dir():
            continue
        for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if apps and _key(d.name) in apps[1]:
                add(delete, "app", d, "files of an app that is no longer installed")
        gone = {x["path"] for x in delete}
        for dirpath, dirs, files in os.walk(root, topdown=True):
            here = Path(dirpath)
            dirs[:] = [x for x in dirs if not x.startswith(".") and str(here / x) not in gone
                       and not (here == root and _key(x) in app_keys)]
            for name in files:
                f = here / name
                try:
                    st = f.stat()
                except OSError:
                    continue
                age = now - st.st_mtime
                if root == MEDIA and st.st_size < EMPTY_VIDEO_BYTES and VIDEO_NAME.search(name) and age >= EMPTY_VIDEO_MINUTES * 60:
                    add(delete, "video", f, "empty video (the recording failed)")
                else:
                    _old_copy(add, delete, f, now)
            if here != root and not dirs and not files and _empty(here):
                add(delete, "folder", here, "empty folder")
    # Empty folders inside www (outside community, which HACS manages).
    www = CONFIG / "www"
    if www.is_dir():
        for root, dirs, files in os.walk(www):
            rootp = Path(root)
            if rootp == www or "community" in rootp.relative_to(www).parts[:1]:
                continue
            if not dirs and not files and _empty(rootp):
                add(delete, "folder", rootp, "empty folder")

    result = {"delete": delete, "report": report}
    HERE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _repair_images() -> str:
    try:
        got = _supervisor_request("POST", "/supervisor/repair", 45)
    except Exception as err:  # noqa: BLE001 - report any failure, never crash
        return f"failed ({err.__class__.__name__})"
    if got is None:
        return "skipped (no Supervisor access)"
    return "done" if got[0] == 200 else f"failed ({got[0]})"


def _only() -> set[str] | None:
    """The items picked in the card (None: everything the scan found). The file is used once."""
    try:
        text = ONLY.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        ONLY.unlink()
    except OSError:
        pass
    return {line.strip() for line in text.splitlines() if line.strip()}


def clean() -> dict:
    try:
        last = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"deleted": [], "errors": ["no scan to act on - run a scan first"], "images": "skipped", "freed_mb": 0}
    only = _only()
    still = {i["path"] for i in scan()["delete"]}  # check again: only delete what still qualifies
    deleted, errors, freed = [], [], 0
    for item in last.get("delete", []):
        if item["path"] not in still or (only is not None and item["path"] not in only):
            continue
        path = CONFIG / item["path"]
        try:
            freed += _size(path)
            shutil.rmtree(path) if path.is_dir() else path.unlink()
            deleted.append(item["path"])
        except OSError as err:
            errors.append(f"{item['path']}: {err.strerror}")
    images = _repair_images() if only is None else "skipped"  # unused app images go with a full clean only
    scan()  # refresh the saved list after deleting
    return {"deleted": deleted, "errors": errors, "freed_mb": round(freed / 1e6, 1), "images": images}


def _fmt(items: list[dict]) -> str:
    return "\n".join(f"• {i['path']} ({round(i['bytes'] / 1e6, 1)} MB): {i['why']}" if i["bytes"] else f"• {i['path']}: {i['why']}" for i in items)


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if mode == "clean":
        r = clean()
        lines = [f"Deleted {len(r['deleted'])} item(s), freed {r['freed_mb']} MB."] + [f"• {p}" for p in r["deleted"]]
        lines += [f"Unused app images: {r['images']}."] + [f"Error: {e}" for e in r["errors"]]
        print(json.dumps({"count": len(r["deleted"]), "errors": len(r["errors"]), "message": "\n".join(lines)}))
        return
    r = scan()
    mb = round(sum(i["bytes"] for i in r["delete"]) / 1e6, 1)
    parts = []
    if r["delete"]:
        parts.append(f"Can be deleted ({mb} MB):\n" + _fmt(r["delete"]))
    if r["report"]:
        parts.append("Needs your action:\n" + _fmt(r["report"]))
    print(json.dumps({"count": len(r["delete"]), "report": len(r["report"]), "mb": mb, "message": "\n\n".join(parts) or "Nothing to clean."}))


if __name__ == "__main__":
    main()
