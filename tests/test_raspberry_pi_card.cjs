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
  assert.match(src, /CARD_VERSION = '2\.2\.0-beta\.1'/);
});

test('finds the System Monitor sensors by themselves', () => {
  const d = get('detectSensors')(hass);
  assert.equal(d.cpu, 'sensor.system_monitor_processor_use');
  assert.equal(d.cpu_temperature, 'sensor.system_monitor_processor_temperature');
  assert.equal(d.ram, 'sensor.system_monitor_memory_usage');
  assert.equal(d.last_boot, 'sensor.system_monitor_last_boot');
  assert.equal(d.power, 'binary_sensor.rpi_power_status');
});

test('beta does not export or apply script/automation/configuration from the card', async () => {
  assert.doesNotMatch(src, /Copy scripts\.yaml snippet|Copy automations\.yaml snippet|Copy configuration\.yaml guidance|Apply maintenance setup/);
  await assert.rejects(get('setupMaintenance')(hass, { maintenance: true }), /Beta 2\.2\.0/);
  await assert.rejects(get('teardownMaintenance')(hass, { maintenance: true }), /Beta 2\.2\.0/);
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
