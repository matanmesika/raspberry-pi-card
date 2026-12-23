#!/usr/bin/env python3
"""Raspberry Pi Card maintenance helper. Runs locally on Home Assistant, called by one shell_command.

Installed by HACS together with the Raspberry Pi Card (www/community/raspberry-pi-card/) and updated with it.
Nothing here runs by itself: only the shell_command line you paste into configuration.yaml calls it:

  raspberry_pi_maintenance: python3 /config/www/community/raspberry-pi-card/raspberry_pi_maintenance.py {{ args | default('scan') }}

Commands (args):
  scan  [options]               find junk files and real problems, print a JSON summary (nothing is deleted)
  clean [id ...] [options]      delete what the last scan found: all of it, or only the given ids.
                                Every item is checked again (same options) right before it is deleted
  tuya  [--folder-only]         put Tuya Local device configs back after a Tuya Local update
  clips --folders a,b [--hours 24]
                                delete saved videos older than --hours, only in the given folders under /media
  plant-test                    create marked test files (rpi_card_test_*) in every place the scan looks,
                                dated so that they qualify; a scan then finds them and clean deletes them

Options (scan and clean):
  --backup-days N   old backup copies (x.bak, x.old, "x copy.yaml" ...) older than N days      (7)
  --junk-days N     temporary / system files (.DS_Store, *.tmp, half downloads) older than N days (1)
  --fault-days N    crash logs (home-assistant.log.fault) older than N days                       (7)
  --tts-days N      cached text-to-speech audio older than N days                                 (30)
  --video-minutes N empty videos (failed recordings, under 10 KB) older than N minutes            (10)
  --large-mb N      report single files bigger than N MB (0: off)                                   (500)
  --db-mb N         report a database bigger than N MB (0: off)                                     (2000)
  --keep-days N     clean moves items to Recently deleted and deletes them for good after N days    (14)
                    (0: delete right away)

More commands:
  list                          what is in Recently deleted (nothing is scanned or changed)
  restore [id ...|all]          put items from Recently deleted back where they were (never overwrites)
  purge [id ...|all] [--expired --keep-days N]
                                delete items in Recently deleted for good (--expired: only those older than N days)
  coverage                      which folders a scan walks and which it leaves alone (nothing is changed)

  --protect a,b     your own folders the scan never offers (relative to /config, or /media/..., /share/...;
                    write a space as %20)

Never touched, whatever the options: Home Assistant's own data (.storage, .cloud, deps, image, the
database and its -wal/-shm files, zigbee.db, secrets and the core YAML files, .HA_VERSION, .uuid,
ip_bans.yaml, known_devices.yaml, tokens), installed integrations and HACS cards, apps' data folders,
/ssl and /backup. The OS itself and the apps' own folders are not reachable from Home Assistant.

Its own files (last scan, ignore list) live in /config/raspberry_pi_card/, never in www.
Paths listed in /config/raspberry_pi_card/ignore.txt (one per line, relative to /config or absolute) are never touched.
"""

from __future__ import annotations

import filecmp
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import sys
import time
from pathlib import Path

VERSION = "2.2.0"
CONFIG = Path(os.environ.get("HA_CONFIG_DIR", "/config"))
MEDIA = Path(os.environ.get("HA_MEDIA_DIR", "/media"))
SHARE = Path(os.environ.get("HA_SHARE_DIR", "/share"))
SSL = Path(os.environ.get("HA_SSL_DIR", "/ssl"))
BACKUP = Path(os.environ.get("HA_BACKUP_DIR", "/backup"))
ROOTS = (CONFIG, MEDIA, SHARE, SSL, BACKUP)  # every top folder Home Assistant can see; each is walked to the end
WALK: dict[str, dict] = {}  # what the last walk saw, per top folder (for coverage)
DATA = CONFIG / "raspberry_pi_card"
STATE = DATA / "last_scan.json"
IGNORE = DATA / "ignore.txt"
TEST_TAG = "rpi_card_test"
# Recently deleted: what clean removes is moved here first and deleted for good after --keep-days.
# One folder per place, so big files never have to be copied between locations; hidden, so scans skip it.
QUARANTINE = {"config": DATA / "quarantine", "media": MEDIA / ".rpi_card_quarantine", "share": SHARE / ".rpi_card_quarantine"}
MANIFEST = DATA / "quarantine.json"

DEFAULTS = {"backup_days": 7.0, "junk_days": 1.0, "fault_days": 7.0, "tts_days": 30.0, "video_minutes": 10.0,
            "large_mb": 500.0, "db_mb": 2000.0, "keep_days": 14.0}
PROTECT: list[Path] = []  # the user's own folders (--protect): only looked at, like system folders
EMPTY_VIDEO_BYTES = 10_000

BACKUP_NAME = re.compile(
    r"\.(bak|bk|bkp|bck|backup|orig|old|prev|save|sav|rej)\d*($|[. (~]|[-_]\d)"
    r"|[_-](bak|bkp|bck|backup)\d*($|[. (]|[-_]\d)"
    r"|_before_|~$"
    r"|( - |[ _(])copy\)?(\.[a-z0-9]+)?$",
    re.IGNORECASE,
)
JUNK_NAME = re.compile(
    r"^(\.ds_store|thumbs\.db|desktop\.ini|\.directory)$|^\._.+"
    r"|\.(swp|swo|swn|tmp|temp|part|partial|crdownload|download)$",
    re.IGNORECASE,
)
SYSTEM_FILE = re.compile(r"^home-assistant(_v2\.db(-wal|-shm|-journal)?|\.log(\.1)?)$", re.IGNORECASE)
# Files in /config Home Assistant (or an integration) needs: never offered, whatever their name looks like.
CORE_FILES = re.compile(
    r"^(configuration|secrets|automations|scripts|scenes|customize|groups|ui-lovelace|known_devices|ip_bans"
    r"|google_calendars)\.ya?ml$"
    r"|^\.(ha_version|uuid|ha_run\.lock|google\.token|.*\.token)$"
    r"|^zigbee\.db(-wal|-shm|-journal)?$|^.*\.conf$|^.*\.(sqlite|sqlite3|db)(-wal|-shm|-journal)?$",
    re.IGNORECASE,
)
# Folders in /config that hold Home Assistant's own data (only looked at, never offered).
CORE_DIRS = {"deps": "Python packages Home Assistant installs", "image": "images uploaded to Home Assistant",
             "tts": None, "lib": "Python packages", "zha_quirks": None}
CORRUPT_DB = re.compile(r"^home-assistant_v2\.db\.corrupt\.", re.IGNORECASE)
FAULT_LOG = re.compile(r"^home-assistant\.log\.(fault|old|\d+)$", re.IGNORECASE)
VIDEO_NAME = re.compile(r"\.(mp4|mkv|mov|avi|webm|ts|m4v)$", re.IGNORECASE)
APP_DIRS = {"zigbee2mqtt", "esphome", "node_red", "nodered", "appdaemon", "matter_server", "music_assistant",
            "frigate", "mosquitto", "zwave_js", "zwavejs2mqtt", "openthread", "deconz", "influxdb", "grafana", "vscode"}
SYSTEM_DIRS = {".storage", ".cache", ".cloud", "deps", "tts", "blueprints", "custom_components", "www", "themes",
               "image", "backups", "raspberry_pi_card", "tuya_local_custom"}
LOG_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)? (ERROR|WARNING|CRITICAL) \([^)]*\) \[([^\]]+)\] (.*)$")


# ---------- arguments ----------

def _opts(args: list[str]) -> tuple[dict, list[str]]:
    """Options (--name N, --flag) and the remaining words. Unknown or bad options raise ValueError."""
    opts, rest, i = dict(DEFAULTS), [], 0
    flags = {"--folder-only": "folder_only", "--expired": "expired"}
    texts = {"--folders": "folders", "--protect": "protect"}
    while i < len(args):
        a = args[i]
        if a in flags:
            opts[flags[a]] = True
        elif a in texts:
            i += 1
            opts[texts[a]] = args[i] if i < len(args) else ""
        elif a.startswith("--"):
            key = a[2:].replace("-", "_")
            if key not in DEFAULTS and key != "hours":
                raise ValueError(f"unknown option {a}")
            i += 1
            value = float(args[i]) if i < len(args) else -1
            if value < 0 or value > 100000:
                raise ValueError(f"bad value for {a}")
            opts[key] = value
        else:
            rest.append(a)
        i += 1
    PROTECT.clear()
    for p in str(opts.get("protect", "")).split(","):
        p = p.replace("%20", " ").strip().rstrip("/")
        if p and ".." not in p.split("/"):
            PROTECT.append(Path(p) if p.startswith("/") else CONFIG / p)
    return opts, rest


# ---------- small helpers ----------

def _load(name: str) -> dict:
    try:
        return json.loads((CONFIG / ".storage" / name).read_text(encoding="utf-8")).get("data", {})
    except (OSError, ValueError):
        return {}


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _id(path: str) -> str:
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:10]


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(CONFIG))
    except ValueError:
        return str(path)


def _abs(rel: str) -> Path:
    return Path(rel) if rel.startswith("/") else CONFIG / rel


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
    except OSError:
        return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def _empty(path: Path) -> bool:
    try:
        return not any(path.iterdir())
    except OSError:
        return False


def _age_days(path: Path, now: float) -> float | None:
    try:
        return (now - path.stat().st_mtime) / 86400
    except OSError:
        return None


def _ignored() -> set[str]:
    try:
        lines = [x.strip().rstrip("/") for x in IGNORE.read_text(encoding="utf-8").splitlines()
                 if x.strip() and not x.lstrip().startswith("#")]
    except OSError:
        return set()
    return set(lines) | {x.lstrip("/") for x in lines}


DELETABLE_REPORT = {"www", "hidden"}  # needs-action items the card may delete one by one
QUARANTINE_LIKE = re.compile(r"^\..*(quarantine|trash|deleted|recycle)", re.IGNORECASE)


def _newest_days(path: Path, now: float) -> float | None:
    """Days since anything inside a folder last changed."""
    newest = None
    for dirpath, _dirs, files in os.walk(path):  # the files decide; a folder's own date changes when it is copied
        for name in files:
            try:
                m = (Path(dirpath) / name).stat().st_mtime
            except OSError:
                continue
            newest = m if newest is None else max(newest, m)
    if newest is None:
        try:
            newest = path.stat().st_mtime
        except OSError:
            return None
    return (now - newest) / 86400


HIDDEN_WHY = {".storage": "Home Assistant's own data", ".cloud": "Home Assistant Cloud", ".cache": "cache", ".git": "version control"}


def _protected(here: Path, root: Path, app_keys: set[str]) -> str | None:
    """Why a folder is only looked at (never offered for deletion), or None when the junk rules apply."""
    if root == SSL:
        return "certificates"
    if root == BACKUP:
        return "Home Assistant's backups (managed in its backup settings)"
    parts = here.relative_to(root).parts
    if not parts:
        return None
    hidden = next((p for p in parts if p.startswith(".")), None)
    if hidden:
        return HIDDEN_WHY.get(hidden, "hidden folder")
    if "__pycache__" in parts:
        return "Python cache"
    if _key(parts[0]) in app_keys:
        return "an app's data folder"
    if any(here == p or p in here.parents for p in PROTECT):
        return "you protected it in the card"
    if root == CONFIG:
        if CORE_DIRS.get(parts[0]):
            return CORE_DIRS[parts[0]]
        if parts[0] == "deps":
            return "Python packages Home Assistant installs"
        if parts[0] == "custom_components" and len(parts) >= 2:
            return "files of an installed integration"
        if parts[:2] == ("www", "community") and len(parts) >= 3:
            return "files of a card installed through HACS"
        if parts[0] == "raspberry_pi_card":
            return "the card's own data"
        if parts[0] == "tuya_local_custom":
            return "your Tuya Local device configs"
    return None


def _keep_folder(path: Path) -> bool:
    """Folders Home Assistant expects to exist, even when empty."""
    return (path.parent == CONFIG and path.name in SYSTEM_DIRS) or path in (CONFIG / "www" / "community",)


def _ignored_path(path: Path) -> bool:
    ig = _ignored()
    return _rel(path) in ig or str(path) in ig


# ---------- Supervisor (apps), over its local Unix socket ----------

class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _supervisor(path: str):
    socket_path = os.environ.get("SUPERVISOR_SOCKET")
    if not socket_path:
        return None
    conn = _UnixConnection(socket_path, 20)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        return json.loads(resp.read().decode("utf-8")).get("data")
    except Exception:  # noqa: BLE001 - no Supervisor: app checks are skipped
        return None
    finally:
        conn.close()


def _keys(slug: str, name: str) -> set[str]:
    keys = {_key(slug), _key(slug.split("_", 1)[-1]) if "_" in slug else _key(slug), _key(name)}
    return {k for k in keys if len(k) >= 4}


def _apps():
    store, installed = _supervisor("/store/addons"), _supervisor("/addons")
    if store is None or installed is None:
        return None
    mine, known = set(), set()
    for app in installed.get("addons", []):
        mine |= _keys(app.get("slug", ""), app.get("name", ""))
    for app in store.get("addons", []) if isinstance(store, dict) else store:
        known |= _keys(app.get("slug", ""), app.get("name", ""))
    return mine, known - mine


# ---------- what is in use ----------

def _yaml_domains() -> set[str]:
    try:
        text = (CONFIG / "configuration.yaml").read_text(encoding="utf-8")
    except OSError:
        return set()
    return {ln.split(":", 1)[0].strip() for ln in text.splitlines()
            if ln and not ln[0].isspace() and ":" in ln and not ln.startswith("#")}


def _hacs() -> tuple[set[str], set[str]]:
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


# ---------- Tuya Local ----------

def _tuya_entries() -> list[tuple[dict, str]]:
    out = []
    for entry in _load("core.config_entries").get("entries", []):
        if entry.get("domain") == "tuya_local":
            kind = (entry.get("data") or {}).get("type") or (entry.get("options") or {}).get("type")
            if kind:
                out.append((entry, str(kind)))
    return out


def _tuya_missing() -> list[dict]:
    """Tuya Local devices whose device config file is no longer in the integration (they fail to start)."""
    devices = CONFIG / "custom_components/tuya_local/devices"
    if not devices.is_dir():
        return []
    return [{"entry_id": e["entry_id"], "title": e.get("title") or kind, "type": kind}
            for e, kind in _tuya_entries() if not (devices / f"{kind}.yaml").is_file()]


# ---------- scan ----------

def _scan_files(o: dict) -> dict:
    ignored = _ignored()
    entries = {e.get("domain") for e in _load("core.config_entries").get("entries", [])}
    yaml_domains = _yaml_domains()
    hacs_domains, hacs_cards = _hacs()
    delete: list[dict] = []
    report: list[dict] = []
    seen: set[str] = set()
    now = time.time()
    large = o["large_mb"] * 1e6

    def add(target: list, kind: str, path: Path, why: str, size: int | None = None) -> None:
        rel = _rel(path)
        if rel in ignored or str(path) in ignored or rel in seen:
            return
        seen.add(rel)
        target.append({"id": _id(rel), "kind": kind, "path": rel, "why": why,
                       "bytes": _size(path) if size is None else size})

    def check_file(f: Path, media: bool = False) -> None:
        name = f.name.strip()
        try:
            st = f.stat()
        except OSError:
            return
        days = (now - st.st_mtime) / 86400
        if f.parent == CONFIG and CORE_FILES.match(name) and not CORRUPT_DB.match(name):
            return  # Home Assistant needs it
        if SYSTEM_FILE.match(name):
            if name.lower() == "home-assistant_v2.db" and o["db_mb"] and st.st_size > o["db_mb"] * 1e6:
                add(report, "database", f, f"the history database is {round(st.st_size / 1e6)} MB: shorten the recorder history (purge_keep_days) or exclude noisy entities", st.st_size)
            return
        if CORRUPT_DB.match(name):
            add(delete, "database", f, "corrupt database copy Home Assistant set aside")
        elif FAULT_LOG.match(name):
            if days >= o["fault_days"]:
                add(delete, "log", f, f"old crash/rotated log ({int(days)} days old)")
        elif BACKUP_NAME.search(name):
            if days >= o["backup_days"]:
                add(delete, "backup", f, f"old backup copy ({int(days)} days old)")
        elif JUNK_NAME.search(name):
            if days >= o["junk_days"]:
                add(delete, "junk", f, "temporary or system file nobody needs")
        elif media and st.st_size < EMPTY_VIDEO_BYTES and VIDEO_NAME.search(name) and now - st.st_mtime >= o["video_minutes"] * 60:
            add(delete, "video", f, "empty video (the recording failed)")
        elif large and st.st_size > large:
            add(report, "large", f, f"large file ({round(st.st_size / 1e6)} MB)", st.st_size)

    # Integrations and cards that nothing uses.
    cc = CONFIG / "custom_components"
    if cc.is_dir():
        for d in sorted(p for p in cc.iterdir() if p.is_dir() and not p.name.startswith((".", "__"))):
            if d.name in entries or d.name in yaml_domains:
                continue
            if d.name in hacs_domains:
                add(report, "integration", d, "installed in HACS but not set up - uninstall it in HACS")
            else:
                add(delete, "integration", d, "no integration uses it")
    community = CONFIG / "www" / "community"
    if community.is_dir() and hacs_cards:
        for d in sorted(p for p in community.iterdir() if p.is_dir()):
            if d.name not in hacs_cards:
                add(delete, "card", d, "not installed in HACS")

    # Tuya Local configs that disappeared.
    for t in _tuya_missing():
        report.append({"id": _id("tuya:" + t["entry_id"]), "kind": "tuya", "path": f"tuya_local: {t['title']}", "bytes": 0,
                       "why": f"device config {t['type']}.yaml is missing - put it back (Tuya Local restore)", "entry_id": t["entry_id"]})

    # Dashboard resources and dashboards.
    resources = [str(i.get("url", "")).split("?")[0] for i in _load("lovelace_resources").get("items", [])]
    for url in resources:
        if url.startswith("/local/") and not (CONFIG / "www" / url[len("/local/"):]).exists():
            report.append({"id": _id(url), "kind": "resource", "path": url, "bytes": 0,
                           "why": "dashboard resource points to a missing file - remove it in Dashboards > Resources"})
    dash_store = _load("lovelace_dashboards")
    dashboards = {str(d.get("id")) for d in dash_store.get("items", [])}
    storage = CONFIG / ".storage"
    if storage.is_dir() and dash_store:
        for f in sorted(storage.glob("lovelace.*")):
            dash = f.name[len("lovelace."):]
            if dash not in dashboards and dash != "map" and not BACKUP_NAME.search(dash):
                add(report, "dashboard", f, "data of a dashboard that no longer exists")
    www = CONFIG / "www"
    if www.is_dir():
        loaded = {u[len("/local/"):] for u in resources if u.startswith("/local/")}
        for f in sorted(www.rglob("*.js")):
            rel = str(f.relative_to(www))
            if rel.split("/", 1)[0] == "community" or rel in loaded:
                continue
            add(report, "www", f, "JavaScript file no dashboard resource loads")

    # Cached text-to-speech audio.
    tts = CONFIG / "tts"
    if tts.is_dir():
        for f in tts.iterdir():
            days = _age_days(f, now)
            if f.is_file() and days is not None and days >= o["tts_days"]:
                add(delete, "tts", f, f"cached speech ({int(days)} days old)")

    # The whole system, from each top folder down to the last file. Every folder is walked; protected ones are only
    # looked at (counted, and very large files reported), never offered for deletion.
    apps = _apps()
    app_keys = APP_DIRS | (apps[0] | apps[1] if apps else set())
    for d in (MEDIA, SHARE):
        if apps and d.is_dir():
            for sub in sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")):
                if _key(sub.name) in apps[1]:
                    add(delete, "app", sub, "files of an app that is no longer installed")
    gone = {x["path"] for x in delete}
    WALK.clear()
    for root in ROOTS:
        stats = WALK.setdefault(str(root), {"path": str(root), "walked": root.is_dir(), "files": 0, "folders": 0, "protected": {}})
        if not root.is_dir():
            continue
        for dirpath, dirs, files in os.walk(root, topdown=True):
            here = Path(dirpath)
            if here in QUARANTINE.values():
                dirs[:] = []  # Recently deleted has its own list
                continue
            dirs[:] = [x for x in dirs if _rel(here / x) not in gone and str(here / x) not in gone]
            stats["folders"] += 1
            stats["files"] += len(files)
            why = _protected(here, root, app_keys)
            if why:
                # Listed once, at the folder where the protection starts (e.g. tuya_local_custom, not its .in_use).
                anchor = here
                for parent in list(here.relative_to(root).parents)[::-1][1:] + [here.relative_to(root)]:
                    if _protected(root / parent, root, app_keys):
                        anchor = root / parent
                        break
                key = _rel(anchor) if root == CONFIG else str(anchor)
                stats["protected"].setdefault(key, _protected(anchor, root, app_keys))
                if here == anchor and QUARANTINE_LIKE.search(here.name) and here not in QUARANTINE.values():
                    add(report, "hidden", here, "hidden recovery or trash folder of another tool - delete it if you no longer need it")
                for name in files:  # look only: a very large file is still worth knowing about
                    f = here / name
                    try:
                        size = f.stat().st_size
                    except OSError:
                        continue
                    if large and size > large and not SYSTEM_FILE.match(name):
                        add(report, "large", f, f"large file ({round(size / 1e6)} MB, in {why})", size)
                continue
            # A whole backup folder: inside a "Backups" folder, or named like a backup copy, and old enough.
            if here != root and not _keep_folder(here) and (here.parent.name.lower() in ("backups", "backup") or BACKUP_NAME.search(here.name)):
                if here.parent != CONFIG / "backups":
                    days = _newest_days(here, now)
                    if days is not None and days >= o["backup_days"]:
                        add(delete, "backup", here, f"old backup folder ({int(days)} days since the last change)")
                        dirs[:] = []
                        continue
            for name in sorted(files):
                f = here / name
                if here == CONFIG / "tts":
                    continue  # checked by age above
                if (CONFIG / "www") in f.parents and f.name.endswith(".js"):
                    continue  # loose JS in www is reported above
                check_file(f, media=root == MEDIA)
            if here != root and not dirs and not files and _empty(here) and not _keep_folder(here):
                add(delete, "folder", here, "empty folder")
    return {"delete": delete, "report": report}


def _scan_log() -> dict:
    """Real problems from the Home Assistant log (this run and the one before): recurring errors, notification limit."""
    errors: dict[str, dict] = {}
    rate_limited = 0
    for name, run in (("home-assistant.log", "now"), ("home-assistant.log.1", "before")):
        try:
            fh = (CONFIG / name).open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                m = LOG_LINE.match(line.rstrip("\n"))
                if not m:
                    continue
                level, source, message = m.groups()
                low = message.lower()
                if "rate limit" in low and "notification" in low and run == "now":
                    rate_limited += 1
                if level == "WARNING":
                    continue
                src = re.sub(r"^custom_components\.", "", source)
                e = errors.setdefault(src, {"source": src, "count": 0, "before": 0, "last": ""})
                if run == "now":
                    e["count"] += 1
                    e["last"] = message[:200]
                else:
                    e["before"] += 1
                    e["last"] = e["last"] or message[:200]
    top = sorted(errors.values(), key=lambda e: -(e["count"] + e["before"]))[:8]
    return {"errors": top, "error_total": sum(e["count"] for e in errors.values()), "rate_limited": rate_limited}


def _fmt(items: list[dict]) -> str:
    return "\n".join(f"• {i['path']} ({round(i['bytes'] / 1e6, 1)} MB): {i['why']}" if i["bytes"]
                     else f"• {i['path']}: {i['why']}" for i in items)


def scan(o: dict) -> dict:
    files = _scan_files(o)
    log = _scan_log()
    DATA.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"at": time.time(), "options": o, **files}, indent=2), encoding="utf-8")
    mb = round(sum(i["bytes"] for i in files["delete"]) / 1e6, 1)
    parts = []
    if files["delete"]:
        parts.append(f"Can be deleted ({mb} MB):\n" + _fmt(files["delete"]))
    if files["report"]:
        parts.append("Needs your action:\n" + _fmt(files["report"]))
    if log["rate_limited"]:
        parts.append(f"Phone notification limit reached {log['rate_limited']} times: an automation is sending too many.")
    if log["errors"]:
        parts.append("Recurring errors in the log:\n" + "\n".join(
            f"• {e['source']} ×{e['count']}{f' (before the restart ×{e['before']})' if e['before'] else ''}: {e['last'][:120]}" for e in log["errors"][:5]))
    return {"version": VERSION, "count": len(files["delete"]), "report": len(files["report"]), "mb": mb,
            "delete": files["delete"], "needs_action": files["report"], "log": log, "recently_deleted": _quarantine_view(o),
            "message": "\n\n".join(parts) or "Nothing to clean, no recurring errors."}


# ---------- clean ----------

def _manifest() -> list[dict]:
    try:
        items = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save_manifest(items: list[dict]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(MANIFEST)


def _home(path: Path) -> Path:
    for root in (MEDIA, SHARE):
        try:
            path.relative_to(root)
            return root
        except ValueError:
            pass
    return CONFIG


def _qroot(path: Path) -> Path:
    home = _home(path)
    return QUARANTINE["media"] if home == MEDIA else QUARANTINE["share"] if home == SHARE else QUARANTINE["config"]


def _quarantine_view(o: dict | None = None) -> dict:
    keep = (o or DEFAULTS)["keep_days"]
    now = time.time()
    items = []
    for q in _manifest():
        if not Path(q["stored"]).exists() and q.get("kind") != "folder":
            continue
        age = (now - q["at"]) / 86400
        items.append({"id": q["id"], "path": q["path"], "why": q.get("why", ""), "bytes": q.get("bytes", 0),
                      "days": round(age, 1), "left": max(0.0, round(keep - age, 1))})
    return {"items": items, "count": len(items), "mb": round(sum(i["bytes"] for i in items) / 1e6, 1), "keep_days": keep}


def clean(ids: list[str], o: dict) -> dict:
    try:
        last = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"count": 0, "errors": 1, "freed_mb": 0, "deleted": [], "message": "No scan to act on - run a scan first."}
    ids = [i for i in ids if i != "all"]
    wanted = {i for i in ids if re.fullmatch(r"[0-9a-f]{10}", i)}
    if ids and not wanted:
        return {"count": 0, "errors": 1, "freed_mb": 0, "deleted": [], "message": "No valid item ids given."}
    hold = o["keep_days"] > 0
    deleted, errors, size_total = [], [], 0
    batch = time.strftime("%Y%m%d-%H%M%S")
    manifest = _manifest()
    keep = {CONFIG, MEDIA, SHARE, CONFIG / "www", CONFIG / "www" / "community", CONFIG / "custom_components"} | {CONFIG / d for d in SYSTEM_DIRS}
    # Needs-action items that are plain files or folders (loose www JS, another tool's trash folder) go only when asked
    # for by id, and only while the scan still reports them.
    found_now = _scan_files(o)
    still = {i["path"] for i in found_now["delete"]}  # only what still qualifies right now, with the same options
    asked = [i for i in last.get("report", []) if wanted and i.get("id") in wanted and i.get("kind") in DELETABLE_REPORT
             and i["path"] in {r["path"] for r in found_now["report"]}]
    still |= {i["path"] for i in asked}
    for item in last.get("delete", []) + asked:
        if item["path"] not in still or (wanted and item.get("id") not in wanted):
            continue
        path = _abs(item["path"])
        try:
            size = _size(path)
            if hold:
                dest = _qroot(path) / batch / path.relative_to(_home(path))
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(dest))
                manifest.append({"id": _id("q:" + str(dest)), "path": item["path"], "original": str(path), "stored": str(dest),
                                 "at": time.time(), "bytes": size, "why": item.get("why", ""), "kind": item.get("kind", "")})
            else:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
            size_total += size
            deleted.append(item["path"])
        except OSError as err:
            errors.append(f"{item['path']}: {err.strerror}")
            continue
        # A folder left empty by this cleanup goes too (never a root or a system folder); restore makes it again.
        parent = path.parent
        while parent not in keep and _empty(parent) and not _ignored_path(parent):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    if hold:
        _save_manifest(manifest)
    scan(o)  # refresh the saved list
    mb = round(size_total / 1e6, 1)
    head = (f"Moved {len(deleted)} item(s) ({mb} MB) to Recently deleted: restore them in the card, or they are deleted for good after {int(o['keep_days'])} days."
            if hold else f"Deleted {len(deleted)} item(s), freed {mb} MB.")
    lines = [head] + [f"• {p}" for p in deleted] + [f"Error: {e}" for e in errors]
    return {"count": len(deleted), "errors": len(errors), "freed_mb": 0 if hold else mb, "held_mb": mb if hold else 0,
            "deleted": deleted, "held": hold, "message": "\n".join(lines)}


def _pick(ids: list[str]) -> tuple[list[dict], list[dict]]:
    """The manifest split into the picked items and the rest ("all" or no ids: every item)."""
    manifest = _manifest()
    words = [i for i in ids if i.strip()]
    if not words or words == ["all"]:
        return manifest, []
    wanted = {i for i in words if re.fullmatch(r"[0-9a-f]{10}", i)}
    return [q for q in manifest if q["id"] in wanted], [q for q in manifest if q["id"] not in wanted]


def restore(ids: list[str]) -> dict:
    if not ids:
        return {"count": 0, "errors": 1, "message": "Say what to restore: item ids, or all."}
    picked, kept = _pick(ids)
    done, errors = [], []
    for q in picked:
        src, dst = Path(q["stored"]), Path(q["original"])
        if not src.exists() and q.get("kind") == "folder" and not dst.exists():
            dst.mkdir(parents=True, exist_ok=True)  # an empty folder: nothing to move, it is made again
            done.append(q["path"])
            continue
        if not src.exists():
            errors.append(f"{q['path']}: no longer in Recently deleted")
            continue
        if dst.exists():
            errors.append(f"{q['path']}: something new is there now - not overwritten")
            kept.append(q)
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            done.append(q["path"])
        except OSError as err:
            errors.append(f"{q['path']}: {err.strerror}")
            kept.append(q)
    _save_manifest(kept)
    _tidy_quarantine()
    lines = [f"Restored {len(done)} item(s)."] + [f"• {p}" for p in done] + [f"Not restored: {e}" for e in errors]
    return {"count": len(done), "errors": len(errors), "restored": done, "message": "\n".join(lines)}


def purge(ids: list[str], o: dict, expired: bool = False) -> dict:
    if expired:
        cutoff = time.time() - o["keep_days"] * 86400
        manifest = _manifest()
        picked, kept = [q for q in manifest if q["at"] <= cutoff], [q for q in manifest if q["at"] > cutoff]
    else:
        if not ids:
            return {"count": 0, "errors": 1, "message": "Say what to delete for good: item ids, or all."}
        picked, kept = _pick(ids)
    gone, errors, freed = [], [], 0
    for q in picked:
        p = Path(q["stored"])
        try:
            if p.exists():
                freed += _size(p)
                shutil.rmtree(p) if p.is_dir() else p.unlink()
            gone.append(q["path"])
        except OSError as err:
            errors.append(f"{q['path']}: {err.strerror}")
            kept.append(q)
    _save_manifest(kept)
    _tidy_quarantine()
    return {"count": len(gone), "errors": len(errors), "freed_mb": round(freed / 1e6, 1), "deleted": gone,
            "message": f"Deleted for good {len(gone)} item(s), freed {round(freed / 1e6, 1)} MB." if gone else "Nothing to delete for good."}


def _tidy_quarantine() -> None:
    """Empty batch folders inside Recently deleted are removed (never an item that is itself an empty folder)."""
    items = {Path(q["stored"]) for q in _manifest()}
    for root in QUARANTINE.values():
        if not root.is_dir():
            continue
        for dirpath, _dirs, _files in sorted(os.walk(root), key=lambda x: -len(x[0])):
            d = Path(dirpath)
            if d != root and d not in items and _empty(d):
                try:
                    d.rmdir()
                except OSError:
                    pass


def coverage() -> dict:
    """What a scan walks: every top folder to the end, with the protected folders it only looks at."""
    _scan_files(dict(DEFAULTS))
    roots = []
    for stats in WALK.values():
        roots.append({**stats, "protected": [{"path": k, "why": v} for k, v in sorted(stats["protected"].items())]})
    walked = [r for r in roots if r["walked"]]
    return {"count": 0, "roots": roots, "files": sum(r["files"] for r in walked), "folders": sum(r["folders"] for r in walked),
            "not_reached": [r["path"] for r in roots if not r["walked"]], "message": "Coverage"}


# ---------- Tuya Local ----------

def tuya(o: dict, rest: list[str]) -> dict:
    folder_only = bool(o.get("folder_only"))
    src_root = Path(rest[0]) if rest else CONFIG / "tuya_local_custom"
    if not src_root.is_absolute():
        src_root = CONFIG / src_root
    in_use_dir, dst_root = src_root / ".in_use", CONFIG / "custom_components/tuya_local/devices"
    out = {"tuya": [], "entries": [], "devices": [], "saved": [], "missing": [], "errors": []}
    entries = _tuya_entries()
    in_use = {k for _e, k in entries}

    def copy(src: Path, dst: Path) -> bool:
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            return True
        except OSError as err:
            out["errors"].append(f"{src.name}: {err}")
            return False

    restored = set()
    if dst_root.is_dir():
        if not folder_only:  # keep a copy of every config in use, so it can be put back after an update
            for kind in sorted(in_use):
                s, d = dst_root / f"{kind}.yaml", in_use_dir / f"{kind}.yaml"
                if s.is_file() and not (d.is_file() and filecmp.cmp(s, d, shallow=False)) and copy(s, d):
                    out["saved"].append(s.name)
        for folder in [src_root] + ([] if folder_only else [in_use_dir]):
            if not folder.is_dir():
                continue
            for s in sorted(folder.glob("*.yaml")):
                if s.stem in restored or (folder == in_use_dir and s.stem not in in_use):
                    continue
                d = dst_root / s.name
                if not d.exists() and copy(s, d):
                    out["tuya"].append(s.name)
                    restored.add(s.stem)
    for entry, kind in entries:
        if kind in restored:
            out["entries"].append(entry["entry_id"])
            out["devices"].append(entry.get("title") or kind)
    out["missing"] = [t["title"] for t in _tuya_missing()]
    out["count"] = len(out["tuya"])
    msg = (f"Tuya Local: put back {len(out['tuya'])} device config(s): " + ", ".join(out["devices"] or out["tuya"])
           if out["tuya"] else "Tuya Local: nothing to put back.")
    if out["missing"]:
        msg += "\nStill missing (no saved copy): " + ", ".join(out["missing"])
    out["message"] = msg
    return out


# ---------- camera clips ----------

def clips(o: dict) -> dict:
    hours = max(1.0, float(o.get("hours", 24)))
    # "." is /media itself: videos saved straight into it (and its folders) are cleaned too.
    folders = [f.strip().strip("/") or "." for f in str(o.get("folders", "")).split(",") if f.strip()]
    base = MEDIA.resolve()
    roots = []
    for f in folders:
        p = (MEDIA / f).resolve()
        inside = p == base or str(p).startswith(str(base) + os.sep)
        if ".." in f.split("/") or not inside or not p.is_dir() or p in roots:
            continue
        roots.append(p)
    if not roots:
        return {"count": 0, "errors": 0, "freed_mb": 0, "message": "Camera videos: no camera folder chosen (or it doesn't exist) - nothing deleted."}
    cutoff = time.time() - hours * 3600
    deleted, freed, errors = 0, 0, 0
    for root in roots:
        for dirpath, dirs, files in os.walk(root, topdown=True):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                if not VIDEO_NAME.search(name):
                    continue
                f = Path(dirpath) / name
                try:
                    st = f.stat()
                    if st.st_mtime < cutoff:
                        f.unlink()
                        deleted += 1
                        freed += st.st_size
                except OSError:
                    errors += 1
    names = ", ".join("/media" if r == base else str(r.relative_to(base)) for r in roots)
    return {"count": deleted, "errors": errors, "freed_mb": round(freed / 1e6, 1),
            "message": f"Camera videos older than {int(hours)} h in {names}: deleted {deleted}, freed {round(freed / 1e6, 1)} MB."}


# ---------- test files ----------

def plant_test() -> dict:
    """Marked test files in every place the scan looks, old enough to qualify with the default options."""
    old = time.time() - 40 * 86400
    made = []

    def put(path: Path, data: bytes = b"test", aged: bool = True, folder: bool = False) -> None:
        try:
            if folder:
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                if aged:
                    os.utime(path, (old, old))
            made.append(_rel(path))
        except OSError:
            pass

    put(CONFIG / f"{TEST_TAG}_automations.yaml.bak")
    put(CONFIG / f"{TEST_TAG}_dir" / "notes copy.yaml")
    put(CONFIG / f"{TEST_TAG}_dir" / ".DS_Store")
    put(CONFIG / f"{TEST_TAG}_empty", folder=True)
    put(CONFIG / f"home-assistant_v2.db.corrupt.{TEST_TAG}")
    put(CONFIG / "custom_components" / f"{TEST_TAG}_orphan" / "__init__.py")
    put(CONFIG / "www" / "community" / f"{TEST_TAG}-card" / f"{TEST_TAG}-card.js")
    put(CONFIG / "www" / f"{TEST_TAG}-stray.js")
    put(CONFIG / "www" / f"{TEST_TAG}_img" / "logo.png.old")
    put(CONFIG / "tts" / f"{TEST_TAG}.mp3")
    put(CONFIG / f"{TEST_TAG}_dir" / "editor.swp")
    put(CONFIG / f"{TEST_TAG}_dir" / "notes.yaml~")
    put(CONFIG / f"{TEST_TAG}_dir" / "Backups" / "dashboard 20261101" / "dash.json")
    # Must NOT be found: Home Assistant's own files and folders.
    put(CONFIG / f"{TEST_TAG}.conf")
    put(CONFIG / "image" / TEST_TAG / "upload.tmp")
    if MEDIA.is_dir():
        put(MEDIA / f"{TEST_TAG}_camera_old.mp4", b"v" * 200_000, aged=False)
        put(MEDIA / TEST_TAG / "camera" / "clip_old.mkv", b"v" * 200_000, aged=False)
        put(MEDIA / f"{TEST_TAG}_camera_new.mp4", b"v" * 200_000, aged=False)  # recent: Camera videos keeps it
        two_days = time.time() - 2 * 86400
        for p in (MEDIA / f"{TEST_TAG}_camera_old.mp4", MEDIA / TEST_TAG / "camera" / "clip_old.mkv"):
            try:
                os.utime(p, (two_days, two_days))
            except OSError:
                pass
        put(MEDIA / f".{TEST_TAG}_trash" / "old.jpg")
        put(MEDIA / TEST_TAG / "failed_recording.mp4", b"")
        put(MEDIA / TEST_TAG / "download.part")
        put(MEDIA / TEST_TAG / "empty_folder", folder=True)
    if SHARE.is_dir():
        put(SHARE / TEST_TAG / "config.json.bak")
        put(SHARE / TEST_TAG / "Thumbs.db")
        put(SHARE / TEST_TAG / "export.tmp")
    return {"count": len(made), "created": made, "message": f"Created {len(made)} test item(s) named {TEST_TAG}*."}


def main(argv: list[str]) -> int:
    words = [a for a in argv if a.strip()]
    mode = words[0] if words else "scan"
    try:
        o, rest = _opts(words[1:])
        if mode == "scan":
            out = scan(o)
        elif mode == "clean":
            out = clean([x for a in rest for x in a.replace(",", " ").split()], o)
        elif mode == "tuya":
            out = tuya(o, rest)
        elif mode == "clips":
            out = clips(o)
        elif mode == "list":
            out = {**_quarantine_view(o), "message": "Recently deleted"}
        elif mode == "restore":
            out = restore(rest)
        elif mode == "purge":
            out = purge(rest, o, expired=bool(o.get("expired")))
        elif mode == "coverage":
            out = coverage()
        elif mode == "plant-test":
            out = plant_test()
        elif mode == "version":
            out = {"count": 0, "version": VERSION, "message": f"raspberry_pi_maintenance {VERSION}"}
        else:
            raise ValueError(f"unknown command {mode}")
    except ValueError as err:
        out = {"count": 0, "errors": 1, "message": f"Error: {err}"}
        print(json.dumps(out))
        return 2
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
