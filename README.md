# Raspberry Pi Card

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)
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

**Maintenance tab (administrators only)**
- **Optional file maintenance:** basic inventory is read-only; with a compatible administrator-checked Local File Maintenance backend, the same copied UI script can also include explicit quarantine, restore, permanent-delete and retention operations. The card installs no backend. Scan first, select entries, and confirm each mutation.
- **Clean up system:** runs explicitly configured maintenance actions after a second confirmation tap.
- **Free up RAM:** opens the RAM pop-up with every running app, sorted by memory, with a Stop button per app and one button that stops all the apps you chose in the editor. The row shows when it last ran.
- **Scheduled cleanup:** choose days and time in the editor, then copy and manually merge the generated automation. No schedule is created without selected weekdays and a valid time.
- **Health alerts:** shows Home Assistant repairs, apps in error, leftover entities, and the Pi health checks.

**Software pop-up:** Check for updates, the system versions, and every waiting update (system, apps, integrations, devices) with an Install button. A backup is taken first where the update offers one.

**Pop-ups** sit on top of the card and never get bigger than it, and sit in the middle of it. Software and Scheduled cleanup are just big enough to show everything without scrolling; the lists (Health alerts, RAM) have one fixed size and scroll inside only when the list is longer. They take their surface and blur from your theme, have a Back button (Esc also closes them), and the page keeps scrolling while one is open.

**Theme:** colours, borders, radius and hover come from your theme. Set `--raspberry-accent` in a theme or card-mod to change the accent.

## Maintenance

Maintenance is disabled by default, including for administrators. Enable it in the administrator-only editor, choose the actions and copy the relevant snippets. The card never installs, edits or removes scripts, automations, Scheduler jobs or configuration files. Opening the card and saving its settings only changes the dashboard configuration. Existing automation and scripts remain untouched when maintenance is turned off; disable or remove them yourself if desired. Card-level visibility does not replace Home Assistant backend permissions.

### Manual maintenance setup

No additional custom integration is required for native maintenance. Choose cleanup actions, alerts and optional weekly cleanup days/time, then use **Copy Script**, **Copy Automation**, and **Copy Configuration**. A single script and, if alerts or scheduling are selected, a single automation are generated. The buttons only copy text; they never write files or download replacement YAML. Older `manual_maintenance: false` configurations now use manual-only setup.

- [View/copy an example YAML package](docs/manual-maintenance.yaml). The example uses database and leftover entity checks, Sunday at 03:30, and Home Assistant notifications. The editor's export reflects your own selections; no schedule is generated unless both days and a valid time are chosen.
- Open **Settings → Automations & scenes → Scripts**, find the existing `script.raspberry_pi_cleanup`, and choose **Edit in YAML** from the menu. Paste **Copy Script**, then save. If there is no existing script, create a new one with the generated name **Raspberry Pi Cleanup**; verify that its original action key and entity ID are `raspberry_pi_cleanup` / `script.raspberry_pi_cleanup`. Do not create a second script or merely rename an unrelated script's entity.
- Open **Settings → Automations & scenes → Automations**, find the existing Raspberry Pi maintenance automation (older ID `raspberry_pi_health`), and choose **Edit in YAML**. Paste **Copy Automation**, then save. Create it only if absent. The UI assigns or preserves its own storage ID. If the export says no automation is needed, disable the old one manually rather than pasting a comment.
- Only **Copy Configuration** relates to a configuration file. No direct editing of scripts.yaml or automations.yaml is needed for these UI-managed entries.
- Check your configuration before restarting. Save the card with the same settings and `manual_maintenance: true`, and `cleanup_script: script.raspberry_pi_cleanup`. Changing options later requires exporting again and updating the existing script/automation yourself.
- In manual mode, recurring cleanup uses a native time trigger rather than Scheduler. Disable any old duplicate cleanup jobs explicitly. Backup retention is a separate Home Assistant setting, which must be configured manually if selected. Existing Scheduler jobs are not exported.
- Native maintenance needs no companion. Advanced filesystem actions require an already-installed compatible optional Local File Maintenance backend (development candidate 0.1.2 or later). The card exposes only the supported choices and never installs the backend.

Example card configuration:

```yaml
type: custom:raspberry-pi-card
maintenance: true
manual_maintenance: true
cleanup_script: script.raspberry_pi_cleanup
cleanup:
  - database
  - leftovers
alerts: false
notify:
  - persistent_notification
manual_cleanup_days:
  - sun
manual_cleanup_time: "03:30"
```

### `configuration.yaml` — optional manual installation

The HACS card and native maintenance do **not** require any new entry in `configuration.yaml`. The card never overwrites your configuration. In the administrator-only, opt-in **Maintenance files & setup** section, the three copy buttons provide individual UI YAML for Script and Automation and merge-only Configuration guidance. No YAML download buttons are offered.

If your existing configuration already contains the standard includes, no configuration change is needed. The copied configuration guidance deliberately uses comments, so pasting it does not enable or duplicate anything. Review the existing file and uncomment/add only a missing include if your installation uses that layout:

```yaml
# script: !include scripts.yaml
# automation: !include automations.yaml
```

Paste the script and automation snippets into their individual UI editors; do not replace any configuration file. Do not install duplicate IDs alongside an existing script, automation or package. Validate configuration before reloading. The advanced Python tool is separate and needs no new shell command or custom integration in configuration.yaml.

### Advanced file maintenance (optional backend)

This is development code, not a verified HACS release. The existing Local File Maintenance backend must expose `scan_files`, `manage_selected` and, for Tuya recovery, `restore_missing_tuya`. Native Maintenance still works without it. Do not install a second integration if an existing compatible instance is configured.

1. In the backend's options UI, explicitly select the permitted media subdirectories and the dedicated Tuya profile backup directory.
2. In the card editor enable Maintenance; select the desired advanced options (Quarantine, Restore, Delete, Retention, Tuya recovery). For quarantine/delete or enabled retention select media types. Retention is disabled by default, 30 days.
3. Use **Copy Script** and paste into the one existing script in Scripts → Edit in YAML; use **Copy Automation** for the corresponding automation. No extra script, shell command, direct configuration write or automatic installation is generated.
4. In the card scan results, select items and confirm their operation; Quarantine is a separate results tab. The card runs the same generated script using explicit operation and selected IDs. Delete only acts on quarantined media within configured scopes; restore never intentionally overwrites an existing file.
5. Apply the chosen retention policy explicitly with **Apply quarantine retention** (or run the script with `only: set_retention` and `confirm: true`). Its timer runs on the backend only after an authenticated administrator enables it. To switch it off, apply the disabled policy before removing the option. Tuya restore is explicitly confirmed; scheduled userless calls cannot restore profiles.

The card checks the installed script branch before calling it. Ordinary/scheduled cleanup does not perform file mutation. Backend services validate active administrator identity independently of frontend controls. Real Home Assistant runtime testing and HACS reviewer feedback are still required; the standalone [terminal tool](https://github.com/matanmesika/raspberry-pi-card/tree/advanced-maintenance-tools/advanced-maintenance) remains optional and is not required by the connected backend.

### Cleanup options

| Option | Does |
| --- | --- |
| Database | Compacts the recorder database using the native recorder service. |
| Leftover entities | Reports entities their integration no longer provides; an administrator can explicitly disable individual entities. |
| Backups | Choose the desired count; set the actual backup retention manually in Home Assistant settings. |
| System log | Clears the system log using its native service. |
| Additional scripts | Runs only scripts explicitly chosen by the administrator. |

Free up RAM lists the running apps. Bulk stop is limited to explicitly selected app slugs (`ram_apps`) that also pass the card's conservative eligibility check. With no selection bulk stop does nothing. Native cleanup schedules and health alerts are generated together in the YAML automation. Existing Scheduler jobs are not changed or exported.

### Upgrading from earlier versions

Back up and inspect the existing maintenance script and automation. Copy the new snippets and update only those IDs manually. If migrating an existing Scheduler job, review its days and time, select the equivalent schedule in the card, and disable the old duplicate job yourself before enabling the new automation. The card does not migrate or delete anything automatically.

The former unrestricted camera/leftover deletion shell-command paths remain retired. The optional advanced backend supplies scoped, authenticated operations instead. If you need a host-side feature, implement it separately in an appropriately scoped integration or explicit user-managed automation. Review any old `shell_command` entries and scripts yourself; do not remove entries used by other automations. Existing installations can retain dangerous old script actions until they complete the migration.

### Alerts

Sent to the notify entity you choose (or as Home Assistant notifications), one message per event, three lines at most:

| When | Message |
| --- | --- |
| CPU above the limit for 5 min / back below | `The Raspberry Pi CPU has been running hot for 5 minutes.` / `…has cooled down.` |
| Under-voltage / back to normal | `The Raspberry Pi power supply reports under-voltage…` / `…is back to normal.` |
| Disk above the limit | `The Raspberry Pi disk is filling up.` |
| RAM above the limit for 10 min | `The Raspberry Pi RAM has been high for 10 minutes.` |
| The full cleanup starts | `The system cleanup started.` and the steps it will run (`Steps: Database · System log · …`) |
| The full cleanup ends | A summary of the selected maintenance actions. |

Limits are set in the editor (defaults: CPU 75 °C, disk 85 %, RAM 90 %).

## Requirements

- Home Assistant on a Raspberry Pi 4 or 5. Home Assistant OS (or Supervised) gives everything; on other installs the parts that need the Supervisor (apps, updates, board info) are hidden.
- The **[System Monitor](https://www.home-assistant.io/integrations/systemmonitor/)** integration for the gauges and tabs. For the uptime tile, enable its **Last boot** sensor (it is off by default); without it the card uses the Supervisor's boot time.
- Optional: **[Raspberry Pi Power Supply Checker](https://www.home-assistant.io/integrations/rpi_power/)** for the power pill and the under-voltage alerts.
- Maintenance setup needs an admin user. Manual YAML supports native recurring time triggers without Scheduler.

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open a repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)

1. In **HACS**, search for **Raspberry Pi Card** (or click the button above).
2. Choose **Download**. If the repository is not listed, use **HACS → ⋮ → Custom repositories** and add `https://github.com/matanmesika/raspberry-pi-card` with type **Dashboard** as a fallback.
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
3. In Maintenance, list the allowed App slugs in **ram_apps** (only eligible running apps in this list are stopped).
4. Choose optional cleanup days and time in the card editor, then save the card.
5. Copy Script and Automation into their individual UI YAML editors and save. Use Copy Configuration only if includes are missing; check configuration before reloading. To turn off existing maintenance automation, disable it yourself; hiding the card controls does not disable it.

| Visual editor |
| :---: |
| <img src="docs/editor.webp" alt="Card editor" width="420"> |

### Options

| Option | Default | Description |
| --- | --- | --- |
| `name` | board name | Title in the header. |
| `section` | `system` | Tab shown first: `system`, `network`, `memory` or `maintenance`. |
| `maintenance` | `false` | Enables maintenance controls for administrators; manual YAML installation is required. |
| `manual_maintenance` | `true` | Legacy compatibility flag; manual-only installation is always used. |
| `manual_cleanup_days` / `manual_cleanup_time` | — | Optional native recurring cleanup days and time in manual YAML mode. |
| `cleanup` | `[database, leftovers]` | Supported options: `database`, `leftovers`, `backups`, `system_log`. |
| `keep_backups` | `3` | Desired automatic backup retention; set manually in Home Assistant settings. |
| `ram_apps` | `[]` | Explicit list of app slugs eligible for bulk Free up RAM. |
| `cleanup_extra` | — | Your own scripts to run at the end of the cleanup. |
| `alerts` | `true` | The Pi health alerts. |
| `time_format` | `24h` | Clock display: `24h` or `12h` (AM/PM). YAML schedule uses 24-hour values. |
| `cleanup_schedules` / `weekly_cleanup` | — | Legacy configuration; existing schedules are left untouched. Select days/time manually and export again. |
| `notify` | your phone | Who gets the alerts and cleanup messages: one or more `notify.*` targets, `all_phones` (every phone with the Home Assistant app) or `persistent_notification` (Home Assistant notifications). Empty: the phone of whoever sets up the card; when none is found, Home Assistant notifications. A target that was removed is skipped. |
| `alert_temperature` / `alert_disk` / `alert_ram` | `75` / `85` / `90` | Alert limits (°C / % / %). |
| `cpu`, `cpu_temperature`, `ram`, `load`, `fan`, `power`, `last_boot`, `memory_use`, `memory_free`, `swap`, `disk_usage`, `disk_use`, `disk_free`, `ip`, `throughput_in`, `throughput_out`, `network_in`, `network_out`, `packets_in`, `packets_out` | automatic | Override any sensor. |

## Troubleshooting

- **A tile shows "—":** its System Monitor sensor is disabled. Enable it under *Settings → Entities*, or pick another sensor in the editor.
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

**התקנה:** חפשו Raspberry Pi Card ב-HACS והורידו את הכרטיס. אם לא נמצא, הוסיפו את הריפוזיטורי כ-Custom repository מסוג Dashboard. לאחר ההתקנה רעננו את הדפדפן.

**הגדרה:** `type: custom:raspberry-pi-card`. הכרטיס מוצא לבד את החיישנים. בעורך, מנהל מערכת מפעיל Maintenance ובוחר פעולות, התראות, ימים ושעה אם נדרש תזמון. כפתורי ההעתקה מספקים קטעים נפרדים לסקריפט, לאוטומציה והנחיות לקונפיגורציה. את הסקריפט והאוטומציה מדביקים בעורך Edit in YAML בממשק Home Assistant ושומרים. רק אם חסרה הגדרה בקונפיגורציה עורכים את הקובץ. אין התקנה אוטומטית, אין דריסת קבצים ואין שינוי של תזמונים קיימים. כלי ה-Python המורחב זמין בנפרד ב-GitHub להפעלה ידנית בטרמינל ואינו מיועד לעורך הסקריפטים. [דוגמת YAML](docs/manual-maintenance.yaml).
