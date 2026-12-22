#!/usr/bin/env python3
"""Build 2.2.0-beta.1 from v2.1.8: Scheduler UI like AC/boiler, 4 maintenance buttons only."""
from pathlib import Path
import re

p = Path('dist/raspberry-pi-card.js')
t = p.read_text()
t = t.replace("const CARD_VERSION = '2.1.8'", "const CARD_VERSION = '2.2.0-beta.1'")

old_ret = 'return inv + clean + this._ramButton() +'
new_ret = 'return clean + this._ramButton() +'
if old_ret not in t:
    raise SystemExit('maintenance return not found')
t = t.replace(old_ret, new_ret, 1)

needle = 'const setupMaintenance = async (hass, config) => {'
if 'Beta 2.2.0: the card does not create' not in t:
    t = t.replace(
        needle,
        needle + "\n  throw new Error('Beta 2.2.0: the card does not create or update scripts, automations or configuration. UI only.');",
        1,
    )

new_val = """async _validateScheduleScript() {
    const h = this._hass, script = this._c.cleanup_script;
    if (!this._c.maintenance) throw new Error('Enable Maintenance in the card editor first.');
    if (!script || !h.states[script]) throw new Error('Set cleanup_script to an existing script entity (e.g. script.raspberry_pi_cleanup).');
    return script;
  }"""
m = re.search(r'async _validateScheduleScript\(\) \{[\s\S]*?\n  \}\n\n  async _legacyScheduleConfig', t)
if not m:
    raise SystemExit('validateScheduleScript block not found')
t = t[: m.start()] + new_val + '\n\n  async _legacyScheduleConfig' + t[m.end() :]
# m.end() already points after '...Config' so we must not re-add the name incorrectly
# Fix: m includes trailing 'async _legacyScheduleConfig' without '()'
# Use group replacement properly:
m2 = re.search(
    r'(async _validateScheduleScript\(\) \{[\s\S]*?\n  \}\n\n)(async _legacyScheduleConfig)',
    t if False else p.read_text() if False else t,
)
# Re-read original approach: replace whole match
t = p.read_text() if False else t  # keep current t which may be broken; rebuild from file
# Start clean from disk download state is done by workflow; rebuild string from scratch logic:

# Safer: re-run from current file content variable before broken splice
# Actually re-download path is external; fix the broken line if present:
t = t.replace('async _legacyScheduleConfigasync _legacyScheduleConfig', 'async _legacyScheduleConfig')

p.write_text(t)
assert "const CARD_VERSION = '2.2.0-beta.1'" in t
assert 'return inv + clean + this._ramButton()' not in t
assert 'Set cleanup_script to an existing script' in t
assert 'async _legacyScheduleConfigasync' not in t
print('OK', p.stat().st_size)
