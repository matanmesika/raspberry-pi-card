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
- **Optional read-only file inventory:** appears only when File inventory is selected in Maintenance and the separate, administrator-checked local file maintenance integration is already installed. The unified cleanup script also requests a read-only scan when this option is selected. Scan explicitly, then view files, folders, installations, media, videos and backups by category (no automatic scan on opening the dashboard). Protected entries are included; this report does not determine whether files are unused. The card only requests inventory and pages of results; it has no file mutation controls.
- **Clean up system:** runs explicitly configured maintenance actions after a second confirmation tap.
- **Free up RAM:** opens the RAM pop-up with every running app, sorted by memory, with a Stop button per app and one button that stops all the apps you chose in the editor. The row shows when it last ran.
- **Scheduled cleanup:** add real one-time or weekly jobs in the Scheduler integration. No weekdays are selected by default; select weekdays to repeat. Start time opens a centered wheel with the configured clock format.
- **Health alerts:** shows Home Assistant repairs, apps in error, leftover entities, and the Pi health checks.

**Software pop-up:** Check for updates, the system versions, and every waiting update (system, apps, integrations, devices) with an Install button. A backup is taken first where the update offers one.

**Pop-ups** sit on top of the card and never get bigger than it, and sit in the middle of it. Software and Scheduled cleanup are just big enough to show everything without scrolling; the lists (Health alerts, RAM) have one fixed size and scroll inside only when the list is longer. They take their surface and blur from your theme, have a Back button (Esc also closes them), and the page keeps scrolling while one is open.

**Theme:** colours, borders, radius and hover come from your theme. Set `--raspberry-accent` in a theme or card-mod to change the accent.

## Maintenance

Maintenance is disabled by default even for administrators. Only an administrator sees the optional Maintenance switch in the card editor; the tab, maintenance pop-ups, setup and YAML export require explicit opt-in. Administrators can enable Maintenance in the card editor, select the wanted actions and click **Apply maintenance setup**, then save the card. Editing selections alone does not create or update backend configuration. The card creates only its own cleanup script (`script.raspberry_pi_cleanup`) and, when health alerts or legacy cleanup triggers are enabled, one automation (ID `raspberry_pi_health`). It never edits unrelated automations, configuration YAML or the entire dashboard. Opening a dashboard does not install or rewrite scripts. Turning the card option off hides its controls; already installed native scripts and automations remain in Home Assistant until explicitly disabled or removed. Card-level visibility does not replace Home Assistant backend permissions.

### Manual maintenance setup

No additional custom integration is required for native maintenance. Administrators can enable **Manage script and automation manually (YAML)** in the card editor, choose cleanup actions, alerts, and optional weekly cleanup days/time, then use **Copy script & automation (YAML)** or **Download script & automation (YAML)**. A single script and, if alerts or scheduling are selected, a single automation are generated. Neither button writes Home Assistant configuration. The manual mode disables the automatic setup and Scheduler editing controls.

- [View/copy an example YAML package](docs/manual-maintenance.yaml). The example uses database and leftover entity checks, Sunday at 03:30, and Home Assistant notifications. The editor's export reflects your own selections; no schedule is generated unless both days and a valid time are chosen.
- Review the generated package before adding it to your configured [Home Assistant packages](https://www.home-assistant.io/docs/configuration/packages/) directory. Alternatively, copy the script and automation sections into the corresponding existing YAML configuration. Do not create duplicate IDs or replace your entire YAML files.
- Check your configuration before restarting. Save the card with the same settings and `manual_maintenance: true`, and `cleanup_script: script.raspberry_pi_cleanup`. Changing options later requires exporting again and updating the existing script/automation yourself.
- In manual mode, recurring cleanup uses a native time trigger rather than Scheduler. Disable any old duplicate cleanup jobs explicitly. Backup retention is a separate Home Assistant setting, which must be configured manually if selected. Existing Scheduler jobs are not exported.
- Native maintenance does not scan arbitrary host directories, delete/restore host files, quarantine files or restore Tuya Local profiles. Older installations with a separately installed file inventory service may still explicitly request its read-only report; the card does not install or require it.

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

The HACS card and its automatic native maintenance setup do **not** require any new entry in `configuration.yaml`. The card never overwrites your configuration. In the administrator-only, opt-in **Maintenance files & setup** section of the editor, use **Copy configuration.yaml snippet** or **Download configuration.yaml snippet** for the optional manual packages layout. The snippet is not your full configuration and must be merged only if needed. The same section includes the script & automation YAML export and a link to the standalone advanced Python script and its guide.

For administrators who prefer the YAML export, choose **one** of these layouts:

1. **Existing YAML files:** if your configuration already includes these entries, keep them as they are and merge the exported script into `scripts.yaml` and the exported automation into `automations.yaml`. Do not duplicate IDs or add another top-level key.

   ```yaml
   script: !include scripts.yaml
   automation: !include automations.yaml
   ```

2. **Packages:** if you prefer storing the exported YAML together in one file, create `packages/raspberry_pi_maintenance.yaml` under the Home Assistant configuration directory and place the complete export there. Enable packages only if not already configured, by merging this setting into the existing `homeassistant:` mapping:

   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```

   Keep existing script/automation includes and unrelated packages. Do not install the same generated script and automation in both layouts.

Back up the existing configuration, validate it in Home Assistant, and reload or restart as appropriate. These snippets are examples, not replacement configuration files.

The optional standalone advanced file maintenance tool uses a trusted administrator terminal and needs no `shell_command` or custom integration in `configuration.yaml`. It is not a Home Assistant YAML script. Existing site-specific shell commands (camera recording cleanup, Wi-Fi QR generation, etc.) are not supplied by the card; keep any commands still used by your own automations. Never copy another user's complete configuration or credentials.

### Advanced file maintenance (optional separate download)

[Read the standalone administrator terminal tool instructions](https://github.com/matanmesika/raspberry-pi-card/tree/advanced-maintenance-tools/advanced-maintenance). The card links to a [pinned Python script](https://github.com/matanmesika/raspberry-pi-card/blob/45b4600589dd95e77522c126bc68031d3e06686e/advanced-maintenance/raspberry_pi_advanced.py), where GitHub offers the file download. This separate preview branch is not included in the dashboard card's HACS distribution. It provides read-only file inventory, scoped media quarantine, restoration, permanent deletion and configurable retention, and backup/restoration of missing custom Tuya Local profiles. These are manual terminal operations; the card neither installs nor executes the tool, and its native YAML export does not include privileged shell commands. Retention and automatic missing-profile restoration require a separately configured trusted host scheduler. This approach still requires real HAOS validation and reviewer feedback.

### Cleanup options

| Option | Does |
| --- | --- |
| Database | Compacts the recorder database using the native recorder service. |
| Leftover entities | Reports entities their integration no longer provides; an administrator can explicitly disable individual entities. |
| Backups | Configures automatic backup retention when explicitly selected. |
| System log | Clears the system log using its native service. |
| Additional scripts | Runs only scripts explicitly chosen by the administrator. |

Free up RAM lists the running apps. Bulk stop is limited to explicitly selected app slugs (`ram_apps`) that also pass the card's conservative eligibility check. With no selection bulk stop does nothing. New cleanup schedules are stored in the Scheduler integration and call the card-owned cleanup script. Health alerts remain in the card-owned automation. Existing native cleanup triggers are not changed automatically. Use **Move to Scheduler** in Scheduled cleanup to explicitly migrate them; the card removes only its legacy cleanup branch before creating jobs. If a migration is interrupted, review the Scheduler list before recreating missing jobs to avoid duplicate cleanup.

### Upgrading from v1.26.4 and earlier

Before installing the update, disable the old Maintenance automation and back up your configuration. In the updated card editor reapply Maintenance to regenerate the card-owned script and automation, then re-enable the automation after reviewing it. Existing custom automations, files, helpers and YAML are not deleted or migrated automatically.

The former camera video deletion, leftover file deletion and Tuya Local file restoration features are retired from this dashboard card. The optional read-only report does not install the companion integration or enable file mutation. If you need a host-side feature, implement it separately in an appropriately scoped integration or explicit user-managed automation. Review any old `shell_command` entries and scripts yourself; do not remove entries used by other automations. Existing installations can retain dangerous old script actions until they complete the migration.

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
- Maintenance setup needs an admin user. Interactive Scheduler-based jobs optionally use the [Scheduler integration](https://github.com/nielsfaber/scheduler-component); manual YAML mode supports native recurring time triggers without it.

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
4. Click **Apply maintenance setup**, then save the card. To turn maintenance actions off, toggle Maintenance off, click **Disable maintenance actions**, and save.
5. Set the days and time in the card: **Maintenance → Scheduled cleanup**.

| Visual editor |
| :---: |
| <img src="docs/editor.webp" alt="Card editor" width="420"> |

### Options

| Option | Default | Description |
| --- | --- | --- |
| `name` | board name | Title in the header. |
| `section` | `system` | Tab shown first: `system`, `network`, `memory` or `maintenance`. |
| `maintenance` | `false` | Enables maintenance controls for administrators; explicit setup or manual YAML installation is required. |
| `manual_maintenance` | `false` | Manage the generated script and automation manually, without automatic setup or Scheduler. |
| `manual_cleanup_days` / `manual_cleanup_time` | — | Optional native recurring cleanup days and time in manual YAML mode. |
| `cleanup` | `[database, leftovers]` | Supported options: `database`, `leftovers`, `backups`, `system_log`. |
| `keep_backups` | `3` | Automatic backups to keep (with `backups`). |
| `ram_apps` | `[]` | Explicit list of app slugs eligible for bulk Free up RAM. |
| `cleanup_extra` | — | Your own scripts to run at the end of the cleanup. |
| `alerts` | `true` | The Pi health alerts. |
| `time_format` | `24h` | Clock display: `24h` or `12h` (AM/PM). Scheduler always stores 24-hour values. |
| `cleanup_schedules` / `weekly_cleanup` | — | Legacy configuration; existing native schedules are preserved until explicitly migrated. New schedules are created in Scheduler. |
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

**הגדרה:** `type: custom:raspberry-pi-card`. הכרטיס מוצא לבד את החיישנים. בעורך מפעילים Maintenance, מסמנים מה הניקוי עושה, בוחרים לאן נשלחות ההתראות ואילו אפליקציות Free up RAM עוצר. לוחצים Apply maintenance setup ושומרים את הכרטיס. נוצר סקריפט תחזוקה אחד, ואוטומציה אחת אם נבחרו התראות או קיימים טריגרים קודמים של הכרטיס. הכרטיס לא משנה את configuration.yaml ואינו מוחק קבצים או משחזר קונפיגים.

**התקנה ידנית ללא אינטגרציה נוספת:** בעורך הכרטיס בוחרים Manage script and automation manually (YAML), מסמנים פעולות והתראות, ובוחרים ימים ושעה אם רוצים תזמון. Copy script & automation (YAML) מעתיק את הקוד ו-Download שומר קובץ. [דוגמת YAML](docs/manual-maintenance.yaml). אין סריקת מערכת קבצים, מחיקת קבצים או שחזור Tuya במצב העצמאי.

