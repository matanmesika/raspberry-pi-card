# Raspberry Pi Card

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)
[![Release](https://img.shields.io/github/v/release/matanmesika/raspberry-pi-card)](https://github.com/matanmesika/raspberry-pi-card/releases/latest)
[![Validate](https://github.com/matanmesika/raspberry-pi-card/actions/workflows/validate.yml/badge.svg)](https://github.com/matanmesika/raspberry-pi-card/actions/workflows/validate.yml)

A Home Assistant dashboard card for the **Raspberry Pi that runs Home Assistant**. It shows the board, live CPU and RAM gauges, the system, network and memory status, and gives you one place to look after the system: a one-tap cleanup, Free up RAM, a cleanup schedule, health alerts with fix buttons, and software updates.

Everything is found automatically. Add the card and it works.

## Screenshots

| System | Network | Memory | Maintenance |
| :---: | :---: | :---: | :---: |
| ![System tab](docs/system.webp) | ![Network tab](docs/network.webp) | ![Memory tab](docs/memory.webp) | ![Maintenance tab](docs/maintenance.webp) |

| Health alerts | Scheduled cleanup | Software | Free up RAM |
| :---: | :---: | :---: | :---: |
| ![Health alerts pop-up](docs/health.webp) | ![Scheduled cleanup pop-up](docs/schedule.webp) | ![Software pop-up](docs/software.webp) | ![RAM pop-up](docs/ram.webp) |

## Features

**Header and gauges**
- The board name, HA OS version and uptime, and a power-supply pill (*Power OK* / *Under-voltage*).
- A photo of your board (Raspberry Pi 4 or 5, light and dark), shipped inside the card.
- CPU and RAM rings, the same size side by side, that change colour with the load (your theme's success, warning and error colours), with the CPU temperature and the RAM in use (`4.4 / 16.4 GB`) under them. Tap a ring to open its sensor.

**System tab:** temperature and fan speed, CPU load, power supply, uptime, and a **Software** line (Home Assistant, OS and kernel versions, *Up to date* or how many updates are waiting).

**Network tab:** IP address and connection (Ethernet, or Wi-Fi with network name and signal), current speed, data and packets since boot.

**Memory tab:** RAM, disk and swap with bars, the data disk and the active boot slot.

**Maintenance tab**
- **Clean up system:** runs the cleanup (tap twice: the first tap arms the button). Once the cleanup answers, the same row shows it: **N files to delete** or **N deleted**, with an arrow, and a tap opens the **Leftover files** list. There every file and folder has its full path and its own **Delete** button, with **Delete all** on top, and **Deleted last time** lists what was deleted and when until you tap **Clear**. Once everything is deleted and cleared, the row is the Clean up button again.
- **Free up RAM:** opens the RAM pop-up with every running app, sorted by memory, with a Stop button per app and one button that stops all the apps you chose in the editor. The row shows when it last ran.
- **Scheduled cleanup:** pick any days and a time, like an alarm clock. Save closes the pop-up.
- **Health alerts:** shows only what needs attention, with a fix button for each: Home Assistant repairs (fix or ignore), apps that stopped with an error (start), leftover entities (disable), missing dashboard resources (remove), leftover files that need your own action (uninstall in HACS, remove a resource), plus the Pi itself (temperature, under-voltage, disk, RAM).

**Software pop-up:** Check for updates, the system versions, and every waiting update (system, apps, integrations, devices) with an Install button. A backup is taken first where the update offers one.

**Pop-ups** sit on top of the card and never get bigger than it, and all open at the same place, with the title and Back button at the same height. Software and Scheduled cleanup are just big enough to show everything without scrolling; the lists (Leftover files, Health alerts, RAM) have one fixed size and scroll inside only when the list is longer. They take their surface and blur from your theme, have a Back button (Esc also closes them), and the page keeps scrolling while one is open.

**Theme:** colours, borders, radius and hover come from your theme. Set `--raspberry-accent` in a theme or card-mod to change the accent.

## What the card sets up for you

Turn on **Maintenance** in the editor and the card creates and keeps up to date:

| What | Name in Home Assistant | Does |
| --- | --- | --- |
| One script | **System - Clean Up** (`script.raspberry_pi_cleanup`) | The cleanup options you ticked, in order. Run with `only: ram` it does only Free up RAM. It keeps its last 20 runs. |
| One automation | **System - Maintenance & Monitor & Notifications** (named after what you turned on: e.g. **System - Monitor & Notifications** with the alerts only) | The Pi health alerts, the scheduled cleanup and the system events. |
| One small script | **System - Leftover Check** (`script.raspberry_pi_leftover_wait`) | Only with *Removed apps & integrations*: waits for things to go quiet after a removal, then scans. |

Change them from the card, not in their own editors: the card writes them again from its settings. Turning Maintenance off takes the alerts and the schedule out again (the script stays). If you had added the card's alerts to another automation before, the card moves them back into its own automation, so nothing runs twice.

### Cleanup options

Options for things your system doesn't have are not shown.

| Option | Does |
| --- | --- |
| Database | Compacts the database (`recorder.purge` with repack). |
| Leftover entities | Finds entities their integration no longer provides and tells you; the Clean up button disables them. Nothing is deleted. |
| Backups | Keeps only the newest automatic backups (the number you choose). |
| Log | Clears the system log. |
| Tuya Local configs | Puts device configs back after a Tuya Local update removed them, and reloads only the devices that use them. It keeps a copy of the config every set-up Tuya Local device uses, plus any configs you keep in your own folder (`tuya_local_custom`). Runs at every start, right after a Tuya Local update and in the scheduled cleanup. |
| Camera videos | Deletes saved videos of any camera in `/media` older than the hours you choose (Frigate's own folder is left alone). |
| Free up RAM | Stops the apps you chose (they start again at the next reboot if they are set to start on boot). |
| Removed apps & integrations | Scans every folder Home Assistant can reach (`/config`, `/media`, `/share`), weekly and 15 minutes after the last of a burst of removals. It finds the leftover files of integrations and cards you removed, folders of apps that are no longer installed, empty video files (failed recordings), empty folders, old backup copies in any of their names (`x.bak`, `x.bak-<date>`, `x_backup.yaml`, `x.orig`, `x.old`, `x.prev`, `x~`, `x_before_*`, `x copy.yaml` …) once they are 7 days old, and files nobody needs (`.DS_Store`, `Thumbs.db`, editor swap files, `*.tmp`, half downloads) once they are a day old. The system folders of `/config` (`custom_components`, `www`, `.storage`, `deps`, `blueprints`, `themes` and the like) are never searched for these. It deletes them with unused app images: after you tap **Delete** (the default) or by itself. Anything it can't be sure about is only reported. Paths in `/config/scripts/leftover_cleanup_ignore.txt` are never touched. |

Ticking **Tuya Local configs**, **Camera videos** or **Removed apps & integrations** makes the card add what that option needs, through the **File editor** app:

- the helper script, in `/config/scripts/` (from [`helpers/`](helpers), only if no file with that name is there);
- the missing `shell_command:` lines in `configuration.yaml`, or in the file it includes for `shell_command`. A backup is saved first, the configuration is checked, and the change is undone if the check fails.

**Ask first or delete by themselves (`leftover_files`):** with **Ask first** the full list goes to Home Assistant notifications and to the card's **Leftover files** list on the Clean up row (**Delete** per item, or **Delete all**). If the alerts go to a phone with the Home Assistant app, the message also has a **Delete** button. Nothing is deleted until you tap one of them.

**System events:** with these options ticked, the card's automation (`Raspberry Pi 5 - Maintenance & Monitor & Notifications`) also reacts to the system. It puts back the Tuya Local configs at every start and right after a Tuya Local update, which it finds by itself through HACS or the Marketplace. After entities are removed, it scans for leftover files once things go quiet; the small `System - Leftover Check` script it adds waits for this. It also handles the phone's **Delete** button. You don't need an automation of your own for any of this.

Options you don't tick add nothing, and nothing that is already there is changed. Scripts the card added before are brought up to date when you save the card; scripts you wrote yourself are never touched. Restart Home Assistant once afterwards (the editor shows the status and a Restart button).

### Alerts

Sent to the notify entity you choose (or as Home Assistant notifications), one message per event, three lines at most:

| When | Message |
| --- | --- |
| CPU above the limit for 5 min / back below | `The Raspberry Pi CPU has been running hot for 5 minutes.` / `…has cooled down.` |
| Under-voltage / back to normal | `The Raspberry Pi power supply reports under-voltage…` / `…is back to normal.` |
| Disk above the limit | `The Raspberry Pi disk is filling up.` |
| RAM above the limit for 10 min | `The Raspberry Pi RAM has been high for 10 minutes.` |
| The full cleanup starts | `The system cleanup started.` and the steps it will run (`Steps: Database · System log · …`) |
| The full cleanup ends (replaces the start message on the phone) | `The system cleanup finished.` and what every step did on one line (`Database: compacted · Videos deleted: 3 · Files to delete: 2 (1.4 MB)`). When files wait for a yes, the phone message has the **Delete** button. |
| Leftover files found / deleted | `The leftover scan found files of removed apps and integrations to delete.` (with the **Delete** button) / `The leftovers of removed apps and integrations were deleted.` Tapping either message (or the cleanup summary) opens the card's **Leftover files** list: the files waiting to be deleted, and **Deleted last time** with the full path of everything that was deleted (until you tap **Clear**). |

Limits are set in the editor (defaults: CPU 75 °C, disk 85 %, RAM 90 %).

## Requirements

- Home Assistant on a Raspberry Pi 4 or 5. Home Assistant OS (or Supervised) gives everything; on other installs the parts that need the Supervisor (apps, updates, board info) are hidden.
- The **[System Monitor](https://www.home-assistant.io/integrations/systemmonitor/)** integration for the gauges and tabs. For the uptime tile, enable its **Last boot** sensor (it is off by default); without it the card uses the Supervisor's boot time.
- Optional: **[Raspberry Pi Power Supply Checker](https://www.home-assistant.io/integrations/rpi_power/)** for the power pill and the under-voltage alerts.
- Optional, for the cleanup options that add files: the **File editor** app.
- Maintenance setup needs an admin user.

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open a repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)

1. Click the button above, or in **HACS → ⋮ → Custom repositories** add `https://github.com/matanmesika/raspberry-pi-card` with type **Dashboard**.
2. Find **Raspberry Pi Card** and choose **Download**.
3. Reload the browser (on the phone app: close and reopen it).

### Manual

Copy `dist/raspberry-pi-card.js` to `<config>/www/community/raspberry-pi-card/`, then add `/local/community/raspberry-pi-card/raspberry-pi-card.js` as a **JavaScript module** under **Settings → Dashboards → ⋮ → Resources**.

## Setup

Add the card from the dashboard editor (**Add card → Raspberry Pi Card**), or with YAML:

```yaml
type: custom:raspberry-pi-card
```

The sensors are found automatically from System Monitor and the Power Supply Checker. Then, in the editor:

1. Turn on **Maintenance**.
2. Tick the cleanup options you want, choose who gets the alerts and set the limits.
3. Under **RAM: Free up RAM**, pick the apps you don't need running all the time.
4. Set the days and time in the card: **Maintenance → Scheduled cleanup**.

| Visual editor |
| :---: |
| <img src="docs/editor.webp" alt="Card editor" width="420"> |

### Options

| Option | Default | Description |
| --- | --- | --- |
| `name` | board name | Title in the header. |
| `section` | `system` | Tab shown first: `system`, `network`, `memory` or `maintenance`. |
| `maintenance` | `false` | Creates the cleanup script and the automation (see above). |
| `cleanup` | `[database, leftovers]` (+ `tuya_restore` when Tuya Local is found) | Cleanup options: `database`, `leftovers`, `backups`, `system_log`, `tuya_restore`, `camera_clips`, `ram_apps`, `file_leftovers`. |
| `leftover_files` | `ask` | With `file_leftovers`: `ask` (a Delete button on the phone, or the Leftover files list on the Clean up row) or `auto` (deleted by themselves). |
| `tuya_restore_scope` | `in_use` | With `tuya_restore`: `in_use` (every config the Tuya Local devices use, plus your folder) or `folder` (only your folder). |
| `keep_backups` | `3` | Automatic backups to keep (with `backups`). |
| `camera_clip_hours` | `24` | Age in hours after which camera videos are deleted (with `camera_clips`). |
| `ram_apps` | — | App slugs Free up RAM stops. |
| `cleanup_extra` | — | Your own scripts to run at the end of the cleanup. |
| `alerts` | `true` | The Pi health alerts. |
| `weekly_cleanup` | `true` | The scheduled cleanup. |
| `cleanup_schedules` | Sunday 03:30 | Set in the card; e.g. `[{days: [fri], time: "03:30", enabled: true}]`. |
| `notify` | your phone | Who gets the alerts and cleanup messages: one or more `notify.*` targets, `all_phones` (every phone with the Home Assistant app) or `persistent_notification` (Home Assistant notifications). Empty: the phone of whoever sets up the card; when none is found, Home Assistant notifications. A target that was removed is skipped. |
| `alert_temperature` / `alert_disk` / `alert_ram` | `75` / `85` / `90` | Alert limits (°C / % / %). |
| `cpu`, `cpu_temperature`, `ram`, `load`, `fan`, `power`, `last_boot`, `memory_use`, `memory_free`, `swap`, `disk_usage`, `disk_use`, `disk_free`, `ip`, `throughput_in`, `throughput_out`, `network_in`, `network_out`, `packets_in`, `packets_out` | automatic | Override any sensor. |

## Troubleshooting

- **A tile shows "—":** its System Monitor sensor is disabled. Enable it under *Settings → Entities*, or pick another sensor in the editor.
- **A cleanup option says "restart Home Assistant":** the commands were added; Home Assistant loads `shell_command` only at startup.
- **An old version still shows after an update:** reload the browser, or close and reopen the phone app.

## Tests

```sh
node --test tests/test_raspberry_pi_card.cjs
```

## License

[MIT](LICENSE) © 2026 Matan Mesika

This is an unofficial project, not affiliated with Raspberry Pi Ltd. Raspberry Pi is a trademark of Raspberry Pi Ltd.

---

## עברית — בקצרה

כרטיס ל-Home Assistant ל-Raspberry Pi שמריץ את המערכת: תמונת הלוח, טבעות CPU ו-RAM, לשוניות מערכת, רשת וזיכרון, ותחזוקה במקום אחד: ניקוי בלחיצה, שחרור RAM, תזמון ניקוי, התראות בריאות עם כפתורי תיקון, ועדכוני תוכנה.

**התקנה:** HACS → Custom repositories → `https://github.com/matanmesika/raspberry-pi-card` (סוג Dashboard) → Download, ואז רענון הדפדפן.

**הגדרה:** `type: custom:raspberry-pi-card`. הכרטיס מוצא לבד את החיישנים. בעורך מפעילים Maintenance, מסמנים מה הניקוי עושה, בוחרים לאן נשלחות ההתראות ואילו אפליקציות Free up RAM עוצר. הכרטיס יוצר סקריפט אחד (Raspberry Pi 5 - Clean Up) ואוטומציה אחת (Raspberry Pi 5 - Maintenance & Monitor & Notifications), ומוסיף ל-configuration.yaml רק את מה שהאפשרויות המסומנות צריכות.
