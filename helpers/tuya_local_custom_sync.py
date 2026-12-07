#!/usr/bin/env python3
"""Put Tuya Local device configs back after a Tuya Local update.

Tuya Local updates replace custom_components/tuya_local, so a device config that
is not part of the new release disappears and the device stops working.

Two sources are used to put configs back:
  - Your own folder (/config/tuya_local_custom, or the folder given as an
    argument): configs you keep there yourself. They are never changed here.
  - The devices set up in Tuya Local (default): every run keeps a copy of the
    config each set-up device uses, in the hidden .in_use folder inside your
    folder. Pass --folder-only to use your own folder alone.

A config is copied back only when the integration has no file with that name, so
once a Tuya Local release includes the device, the released version is used.
When both sources have a config, yours is used.

After a restore, the Tuya Local entries that use a restored config are reloaded.
A device whose config was missing at startup fails to set up and has no
entities, so the entries are matched by the config name Tuya Local stores in
each entry ("type").

  tuya_local_custom_sync.py [folder] [--folder-only]

Prints JSON: {"tuya": [...files], "entries": [...entry ids],
              "devices": [...entry titles], "saved": [...files], "errors": [...]}.
Installed by the Raspberry Pi card.
"""

import filecmp
import json
import os
import pathlib
import shutil
import sys

CONFIG = pathlib.Path(os.environ.get("HA_CONFIG_DIR", "/config"))
ARGS = [a for a in sys.argv[1:] if a.strip()]
FOLDER_ONLY = "--folder-only" in ARGS
FOLDERS = [a for a in ARGS if not a.startswith("--")]
TUYA_SRC = pathlib.Path(FOLDERS[0]) if FOLDERS else CONFIG / "tuya_local_custom"
if not TUYA_SRC.is_absolute():
    TUYA_SRC = CONFIG / TUYA_SRC
IN_USE = TUYA_SRC / ".in_use"
TUYA_DST = CONFIG / "custom_components/tuya_local/devices"
ENTRIES_FILE = CONFIG / ".storage/core.config_entries"

result = {"tuya": [], "entries": [], "devices": [], "saved": [], "errors": []}


def tuya_entries() -> list:
    """The Tuya Local entries and the config name ("type") each one uses."""
    try:
        entries = json.loads(ENTRIES_FILE.read_text(encoding="utf-8"))["data"]["entries"]
    except (OSError, ValueError, KeyError) as err:
        result["errors"].append(f"config entries: {err}")
        return []
    out = []
    for entry in entries:
        if entry.get("domain") != "tuya_local":
            continue
        kind = (entry.get("data") or {}).get("type") or (entry.get("options") or {}).get("type")
        if kind:
            out.append((entry, str(kind)))
    return out


def copy(src: pathlib.Path, dst: pathlib.Path) -> bool:
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
    except OSError as err:
        result["errors"].append(f"{src.name}: {err}")
        return False


entries = tuya_entries()
in_use = {kind for _entry, kind in entries}
restored = set()

if TUYA_DST.is_dir():
    # 1. Keep a copy of the config every set-up device uses (only when it changed).
    if not FOLDER_ONLY:
        for kind in sorted(in_use):
            src = TUYA_DST / f"{kind}.yaml"
            dst = IN_USE / f"{kind}.yaml"
            if src.is_file() and not (dst.is_file() and filecmp.cmp(src, dst, shallow=False)):
                if copy(src, dst):
                    result["saved"].append(src.name)

    # 2. Put back what is missing: your own configs first, then the copies of the ones in use.
    sources = [TUYA_SRC] + ([] if FOLDER_ONLY else [IN_USE])
    for folder in sources:
        if not folder.is_dir():
            continue
        for src in sorted(folder.glob("*.yaml")):
            if src.stem in restored:
                continue
            if folder == IN_USE and src.stem not in in_use:
                continue  # a device that was removed: its old config is not needed
            dst = TUYA_DST / src.name
            if not dst.exists() and copy(src, dst):
                result["tuya"].append(src.name)
                restored.add(src.stem)

# 3. Reload the devices that use a restored config.
for entry, kind in entries:
    if kind in restored:
        result["entries"].append(entry["entry_id"])
        result["devices"].append(entry.get("title") or kind)

print(json.dumps(result))
