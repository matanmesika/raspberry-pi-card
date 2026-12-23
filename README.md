# Raspberry Pi Card — 2.2.0

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)
[![Release](https://img.shields.io/github/v/release/matanmesika/raspberry-pi-card)](https://github.com/matanmesika/raspberry-pi-card/releases/latest)
[![Validate](https://github.com/matanmesika/raspberry-pi-card/actions/workflows/validate.yml/badge.svg)](https://github.com/matanmesika/raspberry-pi-card/actions/workflows/validate.yml)

A Home Assistant card for the Raspberry Pi that runs Home Assistant: board photo, CPU/RAM gauges, System / Network / Memory tabs, and optional maintenance for administrators.

## Screenshots

| System | Network | Memory | Maintenance |
| :---: | :---: | :---: | :---: |
| ![System tab](docs/system.webp) | ![Network tab](docs/network.webp) | ![Memory tab](docs/memory.webp) | ![Maintenance tab](docs/maintenance.webp) |

| Health alerts | Scheduled cleanup | Software | Free up RAM |
| :---: | :---: | :---: | :---: |
| ![Health alerts pop-up](docs/health.webp) | ![Scheduled cleanup pop-up](docs/schedule.webp) | ![Software pop-up](docs/software.webp) | ![RAM pop-up](docs/ram.webp) |

## What it does

- System status from System Monitor, the Supervisor and the Raspberry Pi power checker (found automatically)
- **Maintenance** (administrators, opt-in): Clean up system, Free up RAM, Scheduled cleanup (Scheduler integration), Health alerts
- **Clean up system** scans the whole system and lists what it found: open it after a scan to delete items one by one, or all at once
- **Recently deleted**: deleted items wait there for a number of days you choose (default 14), so you can restore them; then they are deleted for good
- **Health alerts** show real problems: integrations that failed to start, devices offline for over an hour, Repairs, apps that stopped, leftover entities, recurring errors in the log, the phone notification limit, and Tuya Local devices whose config file is missing

## What HACS installs

| File | Where | What it is |
|---|---|---|
| `raspberry-pi-card.js` | `/config/www/community/raspberry-pi-card/` | the card (HACS also adds it as a dashboard resource) |
| `raspberry_pi_maintenance.py` | the same folder | the helper that scans, deletes, restores and cleans camera videos |

Both are updated with every card update. The helper keeps its own data in `/config/raspberry_pi_card/` (last scan, `ignore.txt`, the Recently deleted list) and creates it on its first run.

## What you add yourself

The card never writes to `configuration.yaml`, `scripts.yaml` or `automations.yaml`. The card editor has **Maintenance → Setup files**: pick your options, then copy three snippets into your own files:

| Snippet | What it is | After pasting |
|---|---|---|
| `configuration.yaml` | one `shell_command` line (`raspberry_pi_maintenance`) that runs the helper; the task is chosen in its `args` | restart Home Assistant once |
| `scripts.yaml` | the cleanup script (`raspberry_pi_cleanup`), built from your options | reload scripts |
| `automations.yaml` | the health-alert automation (`id: raspberry_pi_health`) | reload automations |

A ✓ next to a snippet means it is already in Home Assistant. Without the snippets the card still shows the system; cleanup, scan and alerts need them.

Copy the script and the automation again after changing options in the editor (steps, days, ranges, who gets messages): the values are written into them. The `configuration.yaml` line does not change between versions.

### Integrations it uses

- **System Monitor** (required): CPU, RAM and disk
- **Supervisor** (Home Assistant OS): apps and backups
- **Raspberry Pi Power Supply Checker** (optional): under-voltage
- **Scheduler** (optional, HACS): scheduled cleanup
- **Tuya Local** (optional): putting device configs back after an update
- **Home Assistant mobile app** (optional): phone messages

## The helper

`raspberry_pi_maintenance.py` runs only when the `shell_command` line calls it:

| Task | What it does |
|---|---|
| `scan` | walks the whole system and finds junk: integrations and cards nothing uses, old backup copies and old backup folders, crash logs, corrupt database copies, old cached speech, failed recordings, temporary files, empty folders, files of removed apps, other tools' trash folders. It reports what needs your action (missing resources, data of deleted dashboards, JavaScript files nothing loads) and reads the log for recurring errors and the phone notification limit |
| `clean [ids]` | moves what the last scan found to Recently deleted (everything, or the items you pick). Every item is checked again first |
| `list` / `restore [ids]` / `purge [ids]` | Recently deleted: list, put back (never over an existing file), delete for good |
| `tuya` | keeps a copy of every Tuya Local device config in use and puts back the ones an update removed |
| `clips --hours N --folders …` | deletes camera videos older than N hours in the folders you pick (`/media` itself included) |
| `coverage` | shows what the scan walks and which folders it only looks at, and why |

### What the scan walks, and what it never touches

It walks `/config`, `/media`, `/share` and `/ssl` from top to bottom (`/backup` is not reachable from Home Assistant). Some folders are only looked at and counted, never offered for deletion:

- Home Assistant's own data: `.storage`, `.cloud`, `deps`, `image`, the database and its `-wal`/`-shm` files, `zigbee.db`, `secrets.yaml` and the other core YAML files, `.HA_VERSION`, `.uuid`, `ip_bans.yaml`, `known_devices.yaml`, tokens and `.conf` files
- installed integrations (`custom_components/<name>`) and HACS cards (`www/community/<name>`)
- apps' data folders, `tuya_local_custom`, the card's own folder, hidden folders, `/ssl`, `/backup`
- **your own folders**: list them in the editor (**Folders the cleanup never touches**); paths in `/config/raspberry_pi_card/ignore.txt` are never touched either

## Messages

All messages share one format: a title, then one line saying what happened and one line of details (`·` between them). Health alerts are titled **🍓 Raspberry Pi**; cleanup and Tuya Local are **🔧 Raspberry Pi - Maintenance**. Phone messages go through the phone's mobile app service, are grouped on the phone (`group: raspberry_pi`) and never replace an earlier message, so every action stays on record. A failed message never stops the cleanup. In the copied YAML each message is a literal block (`message: |-`): every line of the text is a line of the message.

Tuya Local is checked 2 minutes after a start, 1 minute after a Tuya Local update, and when Tuya Local could not set up a device for 10 minutes (not when a device is only offline). A message comes only when a config was put back or is still missing.

## Install

1. HACS → Raspberry Pi Card → install.
2. Add the card:

```yaml
type: custom:raspberry-pi-card
maintenance: true   # optional, administrators only
```

3. Optional: card editor → Maintenance → Setup files → copy the snippets.

## Tests

```sh
node --check dist/raspberry-pi-card.js
node --test tests/test_raspberry_pi_card.cjs
python -m pytest -q tests/test_raspberry_pi_maintenance.py
```

## License

MIT © 2026 Matan Mesika
