#!/usr/bin/env python3
"""Put your own Tuya Local device configs back after a Tuya Local update.

Tuya Local updates replace custom_components/tuya_local, so device configs you
added yourself disappear. Keep the originals in /config/tuya_local_custom (or the
folder given as the first argument); they are copied back to
custom_components/tuya_local/devices/.

A config is copied only when the integration has no file with that name, so once
a Tuya Local release includes the device, the released version is used.

After a restore, the Tuya Local entries that use a restored config must be
reloaded. A device whose config was missing at startup fails to set up and has no
entities, so the entries are matched by the config name Tuya Local stores in each
entry ("type").

Prints JSON: {"tuya": [...files], "entries": [...entry ids],
              "devices": [...entry titles], "errors": [...]}.
Installed by the Raspberry Pi card.
"""

import json
import pathlib
import shutil
import sys

CONFIG = pathlib.Path("/config")
TUYA_SRC = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else CONFIG / "tuya_local_custom"
TUYA_DST = CONFIG / "custom_components/tuya_local/devices"
ENTRIES_FILE = CONFIG / ".storage/core.config_entries"

result = {"tuya": [], "entries": [], "devices": [], "errors": []}
restored = set()

if TUYA_SRC.is_dir() and TUYA_DST.is_dir():
    for src in sorted(TUYA_SRC.glob("*.yaml")):
        dst = TUYA_DST / src.name
        if not dst.exists():
            try:
                shutil.copy2(src, dst)
                result["tuya"].append(src.name)
                restored.add(src.stem)
            except OSError as err:
                result["errors"].append(f"{src.name}: {err}")

if restored:
    try:
        entries = json.loads(ENTRIES_FILE.read_text())["data"]["entries"]
        for entry in entries:
            if entry.get("domain") == "tuya_local" and entry.get("data", {}).get("type") in restored:
                result["entries"].append(entry["entry_id"])
                result["devices"].append(entry.get("title") or entry["data"]["type"])
    except (OSError, ValueError, KeyError) as err:
        result["errors"].append(f"config entries: {err}")

print(json.dumps(result))
