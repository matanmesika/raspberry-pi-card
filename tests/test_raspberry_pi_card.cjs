const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const elements = new Map();
const context = vm.createContext({
  HTMLElement: class {
    attachShadow() { this.shadowRoot = { addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; }, innerHTML: '' }; return this.shadowRoot; }
    dispatchEvent() { return true; }
    addEventListener() {}
  },
  customElements: { get: (n) => elements.get(n), define: (n, v) => elements.set(n, v) },
  window: { addEventListener() {}, removeEventListener() {} }, console: { info() {}, warn() {} },
  setInterval: () => 0, clearInterval() {}, setTimeout: () => 0, clearTimeout() {}, Date, location: { pathname: '/' },
  CustomEvent: class { constructor(type, o) { this.type = type; Object.assign(this, o); } },
  navigator: { clipboard: { writeText: async () => {} } },
});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../dist/raspberry-pi-card.js'), 'utf8'), context);
const get = (n) => vm.runInContext(n, context);
const src = fs.readFileSync(path.join(__dirname, '../dist/raspberry-pi-card.js'), 'utf8');

const ents = ['processor_use', 'processor_temperature', 'load_15_min', 'memory_usage', 'memory_use', 'memory_free', 'disk_usage', 'ipv4_address_end0', 'last_boot']
  .map((k) => ({ entity_id: `sensor.system_monitor_${k}`, platform: 'systemmonitor' }));
ents.push({ entity_id: 'binary_sensor.rpi_power_status', platform: 'rpi_power' });
const hass = {
  entities: Object.fromEntries(ents.map((e) => [e.entity_id, e])),
  states: { 'sensor.system_monitor_ipv4_address_end0': { state: '192.0.2.10', attributes: {} } },
  services: { recorder: { purge: {} }, system_log: { clear: {} }, hassio: { addon_stop: {} } },
  user: { is_admin: true },
};

test('registers the card, the editor and the card picker entry', () => {
  assert.ok(elements.get('raspberry-pi-card'));
  assert.ok(elements.get('raspberry-pi-card-editor'));
  assert.ok(get('window.customCards').some((c) => c.type === 'raspberry-pi-card'));
});

test('version is beta', () => {
  assert.match(src, /CARD_VERSION = '2\.2\.0-beta\.4'/);
});

test('finds the System Monitor sensors by themselves', () => {
  const d = get('detectSensors')(hass);
  assert.equal(d.cpu, 'sensor.system_monitor_processor_use');
  assert.equal(d.cpu_temperature, 'sensor.system_monitor_processor_temperature');
  assert.equal(d.ram, 'sensor.system_monitor_memory_usage');
  assert.equal(d.last_boot, 'sensor.system_monitor_last_boot');
  assert.equal(d.power, 'binary_sensor.rpi_power_status');
});

test('no manual YAML mode, no writes to Home Assistant files, no retired integrations', () => {
  assert.doesNotMatch(src, /manual_maintenance|manual_cleanup_(days|time)|\(YAML\)|ADVANCED_TOOL_SOURCE|local_file_maintenance|file_inventory|setupMaintenance/);
  assert.doesNotMatch(src, /config\/(script|automation)\/config\/[^`'"]*['"`],\s*\{?\s*(method:\s*)?['"]?POST|callApi\('POST', `config\/(script|automation)/);
  assert.doesNotMatch(src, /hassio_ingress|api\/save/);
  const schema = JSON.stringify(get('editorSchema')({ user: { is_admin: true } }, { maintenance: true }));
  assert.doesNotMatch(schema, /manual_/);
});

const fullHass = { ...hass,
  entities: { ...hass.entities, 'notify.phone': { entity_id: 'notify.phone', platform: 'mobile_app' }, 'climate.x': { entity_id: 'climate.x', platform: 'tuya_local' } },
  states: { ...hass.states, 'camera.door': { state: 'idle', attributes: {} }, 'notify.phone': { state: 'unknown', attributes: {} } } };

test('copy window: automation, generic script and one configuration line', () => {
  const cfg = { maintenance: true, cleanup: ['database', 'files', 'tuya_restore', 'camera_clips'], cleanup_extra: ['script.raspberry_pi_cleanup', 'script.mine'],
    delete_mode: 'auto', backup_days: 14, clip_folders: ['/media/cameras', '../etc', 'door'] };
  assert.throws(() => get('setupFiles')({ user: { is_admin: false } }, cfg));
  const f = get('setupFiles')({ ...fullHass, states: { ...fullHass.states, 'script.mine': { state: 'off', attributes: {} } } }, cfg);
  assert.deepEqual(Object.keys(f).sort(), ['automation', 'configuration', 'script']);
  assert.match(f.configuration, /^shell_command:\n  raspberry_pi_maintenance: "python3 \/config\/www\/community\/raspberry-pi-card\/raspberry_pi_maintenance\.py \{\{ args \| default\('scan'\) \}\}"$/m);
  assert.equal((f.configuration.match(/^  \w+:/gm) || []).length, 1);
  assert.match(f.script, /^raspberry_pi_cleanup:\n  alias: "System - Clean Up"/m);
  assert.match(f.script, /action: "shell_command\.raspberry_pi_maintenance"/);
  assert.match(f.script, /args: "scan \{\{ scan_args \}\}"/);
  assert.match(f.script, /args: "clean all \{\{ scan_args \}\}"/);
  assert.match(f.script, /--backup-days \{\{ backup_days \| default\(14\)/);
  assert.match(f.script, /default\('cameras,door'\)/);
  assert.match(f.script, /delete_mode \| default\('auto'\)/);
  assert.match(f.script, /script\.mine/);
  assert.doesNotMatch(f.script, /"script\.raspberry_pi_cleanup"\n/);
  assert.match(f.automation, /^- id: "raspberry_pi_health"/m);
  assert.match(f.automation, /trigger: "homeassistant"/);
  assert.match(f.automation, /integration_entities\('tuya_local'\)/);
  assert.match(f.automation, /only: "tuya"/);
});

test('generic script fields default to the card choices', () => {
  const s = get('cleanupScript')({ notify: ['notify.phone'], cleanup: ['files'], tts_days: 9, delete_mode: 'ask' }, fullHass);
  assert.deepEqual(s.fields.steps.default, ['files']);
  assert.equal(s.fields.tts_days.default, 9);
  assert.equal(s.fields.backup_days.default, 7);
  assert.equal(s.fields.delete_mode.default, 'ask');
  assert.deepEqual(Object.keys(s.fields).sort(), ['apps', 'backup_days', 'clip_folders', 'clip_hours', 'db_mb', 'delete_mode', 'fault_days', 'junk_days', 'keep_days', 'large_mb', 'only', 'steps', 'tts_days', 'tuya_scope', 'weekly'].sort());
  assert.equal(get('scanArgs')({ backup_days: 0, large_mb: '' }), '--backup-days 0 --junk-days 1 --fault-days 7 --tts-days 30 --large-mb 500 --db-mb 2000 --keep-days 14');
});

test('configuration line only when a helper step is chosen', () => {
  const f = get('setupFiles')(fullHass, { maintenance: true, cleanup: ['database', 'system_log'] });
  assert.match(f.configuration, /^# configuration\.yaml: nothing to add/);
  assert.match(f.script, /purge --expired \{\{ scan_args \}\}/);
});

test('notification steps always carry a message (notify entity and phone app service)', () => {
  const walk = (v, out = []) => { if (v && typeof v === 'object') { if (typeof v.action === 'string' && v.action.startsWith('notify.')) out.push(v); Object.values(v).forEach((x) => walk(x, out)); } return out; };
  const phoneHass = { ...fullHass, services: { ...fullHass.services, notify: { mobile_app_phone: {} } } };
  for (const h of [fullHass, phoneHass]) {
    const s = get('cleanupScript')({ ...get('detectSensors')(h), notify: ['notify.phone'], cleanup: ['database', 'files'] }, h);
    const notes = walk(s);
    assert.ok(notes.length >= 2);
    for (const n of notes) assert.ok(String(n.data?.message ?? '').length > 10, JSON.stringify(n));
  }
});

test('maintenance tab is administrator-only', () => {
  const c = new (elements.get('raspberry-pi-card'))();
  c._config = { maintenance: true };
  for (const u of [undefined, { is_admin: false }]) {
    c._hass = { user: u };
    assert.ok(!c._sections().some((s) => s.id === 'maintenance'));
  }
  c._hass = { user: { is_admin: true } };
  assert.ok(c._sections().some((s) => s.id === 'maintenance'));
});

test('file editor ingress and whole-dashboard save are absent', () => {
  assert.doesNotMatch(src, /ingress_session|lovelace\/config\/save|fileEditor|installHelpers/);
});
