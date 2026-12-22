# Raspberry Pi Card — 2.2.0-beta.1

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matanmesika&repository=raspberry-pi-card&category=plugin)

**Beta** focused on the **card UI**. Script, automation and configuration are **not** created, updated or copied from the card in this build. Those come in a later version.

## What this beta includes

- Board photo, CPU/RAM gauges, System / Network / Memory tabs
- Software pop-up
- Maintenance **UI** (administrators): Clean up system, Free up RAM, Scheduled cleanup (Scheduler when installed), Health alerts
- Theme-aware pop-ups and layout from the 2.1.8 design line

## What this beta does **not** do

- No Apply maintenance setup
- No Copy Script / Automation / Configuration
- No writing to scripts, automations or `configuration.yaml`
- Advanced file helpers are deferred to a later version

If an existing `script.raspberry_pi_cleanup` is already on the system, the Clean up button can still call it. The card does not install or rewrite it.

## Install (beta)

1. HACS → Raspberry Pi Card → install this **pre-release** if offered, or add the repository and pick the beta tag.
2. Reload the browser.

YAML:

```yaml
type: custom:raspberry-pi-card
```

Optional (UI only until the next version):

```yaml
type: custom:raspberry-pi-card
maintenance: true
```

## Tests

```sh
node --check dist/raspberry-pi-card.js
node --test tests/test_raspberry_pi_card.cjs
```

## License

MIT © 2026 Matan Mesika
