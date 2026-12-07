#!/usr/bin/env python3
"""Find and remove leftovers of removed integrations, cards and apps in Home Assistant.

  leftover_cleanup.py scan    find leftovers, save the list, print a JSON summary
  leftover_cleanup.py clean   delete what the last scan found (checked again first),
                              then let the Supervisor remove unused app images

Only things that nothing uses are deleted:
  - custom_components/<domain> with no config entry, no YAML config and no HACS install
  - www/community/<folder> that is not a card installed through HACS
  - empty folders under /config (outside system folders)
  - old backup copies in /config itself (*.bak, *.bak-<date>, *.orig, *_before_*, *.old)
    that are older than 7 days, so a fresh backup stays until you know the change works
Reported only, never deleted:
  - integrations installed through HACS that have no config entry (uninstall them there)
  - dashboard resources whose /local/ file is missing (remove them in the dashboard resources)
Paths in leftover_cleanup_ignore.txt (one per line, relative to /config) are never touched.
Installed by the Raspberry Pi card.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import sys
import urllib.request
from pathlib import Path

CONFIG = Path(os.environ.get("HA_CONFIG_DIR", "/config"))
HERE = CONFIG / "scripts"
STATE = HERE / "leftover_cleanup_last.json"
IGNORE = HERE / "leftover_cleanup_ignore.txt"

# Folders under /config that HA or its apps manage; empty ones there are expected.
# Backup copies left next to the config (by you, an app or a card): deleted once they are this many days old.
BACKUP_DAYS = 7
BACKUP_NAME = re.compile(r"\.bak($|[-._])|\.orig($|\.)|_before_|\.old$", re.IGNORECASE)
# Files Home Assistant itself keeps and rotates: never touched.
SYSTEM_FILES = re.compile(r"^home-assistant(_v2\.db|\.log)", re.IGNORECASE)

SYSTEM_DIRS = {".storage", ".cache", ".cloud", "deps", "tts", "blueprints", "custom_components", "www", "themes", "image", "backups"}


def _load(name: str) -> dict:
    path = CONFIG / ".storage" / name
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("data", {})
    except (OSError, ValueError):
        return {}


def _ignored() -> set[str]:
    try:
        return {line.strip().strip("/") for line in IGNORE.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")}
    except OSError:
        return set()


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
        rel = str(path.relative_to(CONFIG))
        if rel in ignored:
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

    for root, dirs, files in os.walk(CONFIG, topdown=True):
        rootp = Path(root)
        rel_parts = rootp.relative_to(CONFIG).parts
        if rootp == CONFIG:
            dirs[:] = [d for d in dirs if d not in SYSTEM_DIRS and not d.startswith(".")]
            continue
        dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
        if not dirs and not files and rel_parts:
            add(delete, "folder", rootp, "empty folder")
    # Old backup copies in /config itself (files only; folders and system files are left alone).
    now = time.time()
    for f in sorted(p for p in CONFIG.iterdir() if p.is_file()):
        if not BACKUP_NAME.search(f.name) or SYSTEM_FILES.match(f.name):
            continue
        days = (now - f.stat().st_mtime) / 86400
        if days >= BACKUP_DAYS:
            add(delete, "backup", f, f"old backup copy ({int(days)} days old)")
    # Empty folders inside www (outside community, which HACS manages).
    www = CONFIG / "www"
    if www.is_dir():
        for root, dirs, files in os.walk(www):
            rootp = Path(root)
            if rootp == www or "community" in rootp.relative_to(www).parts[:1]:
                continue
            if not dirs and not files:
                add(delete, "folder", rootp, "empty folder")

    result = {"delete": delete, "report": report}
    HERE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _repair_images() -> str:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return "skipped (no Supervisor access)"
    req = urllib.request.Request("http://supervisor/supervisor/repair", method="POST", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return "done" if resp.status == 200 else f"failed ({resp.status})"
    except Exception as err:  # noqa: BLE001 - report any failure, never crash
        return f"failed ({err.__class__.__name__})"


def clean() -> dict:
    try:
        last = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"deleted": [], "errors": ["no scan to act on - run a scan first"], "images": "skipped", "freed_mb": 0}
    still = {i["path"] for i in scan()["delete"]}  # check again: only delete what still qualifies
    deleted, errors, freed = [], [], 0
    for item in last.get("delete", []):
        if item["path"] not in still:
            continue
        path = CONFIG / item["path"]
        try:
            freed += _size(path)
            shutil.rmtree(path) if path.is_dir() else path.unlink()
            deleted.append(item["path"])
        except OSError as err:
            errors.append(f"{item['path']}: {err.strerror}")
    images = _repair_images()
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
