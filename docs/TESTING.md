# Raspberry Pi Card — live test (2.2.0-beta.3)

Tested on Home Assistant 2026.12.3 (HA OS 18.5, Raspberry Pi 5), 22 Dec 2026. Local only; not released yet.

## Setup used

- `configuration.yaml`: one line under the existing `shell_command:` (`raspberry_pi_maintenance`).
- `scripts.yaml` / `automations.yaml`: the cleanup script and the health automation, copied from the card editor (Setup files).
- Card: `cleanup: [database, leftovers, backups, system_log, files, tuya_restore]`, `delete_mode: ask`, default ranges.

## How to repeat

1. Plant marked test files in every place the scan looks (old dates, so they qualify):
   `shell_command.raspberry_pi_maintenance` with `args: plant-test` (15 items named `rpi_card_test*` in /config, www, custom_components, tts, /media, /share).
2. Run **Clean up system** in the card (or `script.raspberry_pi_cleanup`).
3. The Clean up row turns into "N files to delete · tap to see"; the sheet lists them with Delete / Delete all.

## Results

| Test | Result |
|---|---|
| `check_config` after adding the line | valid |
| Restart; shell command loaded | yes |
| Scan time | ~0.5 s |
| 15 planted items found (14 delete, 1 needs action) | 15/15 |
| Delete one item from the card (two taps) | deleted, list refreshed |
| Script, Find and ask | finished, no errors; HA notification with the list; phone start/end messages |
| Script, Find and delete | 17 deleted (13 items + 4 emptied folders); ignored path untouched |
| Full cleanup (all steps) | finished, no errors |
| Automation: Tuya Local after start | ran 2 min after the restart (only: tuya) |
| Copy window marks | ✓ automations.yaml, ✓ scripts.yaml, ✓ configuration.yaml |
| Unit tests | card 10/10, helper 9/9 |

## Recently deleted (restore folder)

| Test | Result |
|---|---|
| Delete 14 found items one by one from the card | all moved to Recently deleted (14 days by default) |
| Restore one item | back in its place, shows in Found again |
| Empty-folder items kept and restorable | fixed (tidy removed them), 13/13 listed |
| Coverage | /config 126 files in 46 folders, /media, /share walked; .storage, deps, blueprints, themes, image, tuya_local_custom, zigbee2mqtt, /ssl skipped; /backup and /addon_configs not mounted |

## Found and fixed during the test

- HA OS writes no `home-assistant.log`: log problems are read from the System Log in the card.
- Auto mode notification listed already-deleted files: now shows what was deleted plus what needs action.
- A separate "Junk files" row and an automatic scan on opening were removed: results show in the Clean up row only after a cleanup scanned.

## Open before the final release

- Real HACS install from a release (the helper must arrive as a release asset).
- Decide on `bubble_card/extra_module_url` (empty folder, likely used by Bubble Card Tools) and `www/ha-tplink-router-card-pr29.js`.
- Push to GitHub and publish.

## Whole-system scan (2026-12-22)

- `coverage` on the live system: /config 3,682 files in 430 folders, /media, /share and /ssl walked; /backup is not mounted for apps (HA keeps its backups there itself).
- Protected folders are walked and counted but never offered: .storage, .cloud, .cache, deps, custom_components/<x>, www/community/<x>, zigbee2mqtt, tuya_local_custom, raspberry_pi_card, /ssl, hidden folders, __pycache__.
- New rules found on the live system: 2 old dashboard backup folders (21 days), and /media/.local_maintenance_quarantine (another tool's trash folder, needs action).
- The "Run Clean up system now" button was removed from the window; the window opens from the Clean up row only after a scan.
- Card tests 10/10, helper tests 16/16.

## Full live test (2026-12-22, 18:35)

- plant-test: 25 items of every kind (backup copies, temp/system files, empty folders, an old backup folder, corrupt DB copy, orphan integration and card, stray JS, cached speech, camera videos in /media and a subfolder, a recent video, empty failed recording, another tool's trash folder, and protected decoys: a .conf in /config and a file in image/).
- Scan: 21 to delete + 4 needing action; the protected decoys were not found.
- Full cleanup (script, delete_mode auto): finished with no errors; camera videos step deleted 3 old videos (0.4 MB) and kept the recent one; 21 items moved to Recently deleted.
- Needs-action items deleted one by one by id (new): 4 more moved to Recently deleted (3.2 MB).
- Scan after: nothing left. Recently deleted: 38 items.
- Card tests 10/10, helper tests 19/19.

## 2026-12-23

- Messages: literal blocks (`|-`) in the copied YAML, 🍓 Raspberry Pi / 🔧 Raspberry Pi - Maintenance, phone mobile app service, `group: raspberry_pi`, no tag. The installed script and automation equal what the card generates.
- Tuya Local trigger: only entities of a device Tuya Local could not set up (`restored: true`); on the live system 0 of 75 entities match while all 4 devices are loaded.
- Removed the unused `raspberry_pi_leftover_wait` id (its registry entry was an orphan).
- Card tests 10/10 (`node --test` too), helper tests 19/19.
