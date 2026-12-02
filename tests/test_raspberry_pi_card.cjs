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
});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../dist/raspberry-pi-card.js'), 'utf8'), context);
const get = (n) => vm.runInContext(n, context);

// A Raspberry Pi 5 with System Monitor, the Power Supply Checker, a Supervisor and Tuya Local.
const ents = ['processor_use', 'processor_temperature', 'load_15_min', 'memory_usage', 'memory_use', 'memory_free', 'disk_usage', 'ipv4_address_end0', 'last_boot']
  .map((k) => ({ entity_id: `sensor.system_monitor_${k}`, platform: 'systemmonitor' }));
ents.push({ entity_id: 'binary_sensor.rpi_power_status', platform: 'rpi_power' }, { entity_id: 'switch.valve', platform: 'tuya_local' });
const hass = {
  entities: Object.fromEntries(ents.map((e) => [e.entity_id, e])),
  states: { 'sensor.system_monitor_ipv4_address_end0': { state: '192.0.2.10', attributes: {} }, 'camera.door': { state: 'idle', attributes: {} } },
  services: { recorder: { purge: {} }, system_log: { clear: {} }, hassio: { addon_stop: {} }, shell_command: { camera_clips_cleanup: {} } },
};

test('registers the card, the editor and the card picker entry', () => {
  assert.ok(elements.get('raspberry-pi-card'));
  assert.ok(elements.get('raspberry-pi-card-editor'));
  assert.ok(get('window.customCards').some((c) => c.type === 'raspberry-pi-card'));
});

test('finds the System Monitor sensors by themselves', () => {
  const d = get('detectSensors')(hass);
  assert.equal(d.cpu, 'sensor.system_monitor_processor_use');
  assert.equal(d.cpu_temperature, 'sensor.system_monitor_processor_temperature');
  assert.equal(d.ram, 'sensor.system_monitor_memory_usage');
  assert.equal(d.last_boot, 'sensor.system_monitor_last_boot');
  assert.equal(d.power, 'binary_sensor.rpi_power_status');
  assert.equal(d.interface, 'end0');
});

test('the cleanup script only uses what the system has', () => {
  const script = get('cleanupScript')({ cleanup: ['database', 'system_log', 'camera_clips', 'tuya_restore', 'file_leftovers', 'ram_apps'], ram_apps: ['core_x'] }, hass);
  const text = JSON.stringify(script);
  assert.ok(text.includes('recorder.purge'));
  assert.ok(text.includes('shell_command.camera_clips_cleanup'));
  assert.ok(!text.includes('tuya_local_custom_sync'), 'Tuya command is not loaded: no Tuya step');
  assert.ok(!text.includes('leftover_scan'), 'leftover commands are not loaded: no leftover step');
  assert.equal(script.mode, 'queued');
  assert.equal(script.trace.stored_traces, 20);
  assert.ok(script.fields.only, 'Free up RAM can run on its own');
});

test('Free up RAM runs on its own with only: ram, then stops', () => {
  const script = get('cleanupScript')({ cleanup: ['database', 'ram_apps'] }, hass), first = script.sequence[0];
  assert.match(first.if[0].value_template, /only/);
  assert.equal(first.then.at(-1).stop, 'Free up RAM done');
  // No list of apps in the script: the card passes the apps it works out each time.
  assert.equal(first.then[0].repeat.for_each, '{{ apps | default([]) }}');
  assert.ok(script.fields.apps, 'the apps come in as a field');
  assert.ok(!script.description.includes('ram_apps'), 'Free up RAM is not a scheduled step');
});

test('alerts and the schedule go into one automation part each, with the chosen days', () => {
  const c = { ...get('detectSensors')(hass), cleanup_script: 'script.raspberry_pi_cleanup', cleanup_schedules: [{ days: ['fri'], time: '03:30', enabled: true }] };
  const alerts = get('healthParts')(c, 'alerts'), cleanup = get('healthParts')(c, 'cleanup');
  assert.ok(alerts.triggers.every((t) => t.id.startsWith('rpi_')));
  assert.ok(alerts.triggers.some((t) => t.id === 'rpi_power_low'));
  assert.equal(JSON.stringify(cleanup.triggers.map((t) => [t.at, t.weekday])), JSON.stringify([['03:30:00', ['fri']]]));
});

test('the leftover helper commands are added only when missing', () => {
  const helpers = get('HELPERS');
  assert.equal(JSON.stringify(helpers.map((h) => h.key)), JSON.stringify(['tuya_restore', 'camera_clips', 'file_leftovers']));
});

test('Free up RAM picks the apps nothing depends on, from what the system reports (no list)', () => {
  const spareApp = get('spareApp');
  assert.equal(spareApp({ boot: 'auto', ingress: true, network: {}, host_network: false, discovery: [], watchdog: false }), true, 'a tool with only a web page');
  assert.equal(spareApp({ boot: 'manual', ingress: false, network: { '80/tcp': 80 } }), true, 'set to start by hand');
  assert.equal(spareApp({ boot: 'auto', ingress: true, network: { '3000/tcp': 3000 } }), false, 'has a network port');
  assert.equal(spareApp({ boot: 'auto', ingress: false, network: {}, discovery: ['mqtt'] }), false, 'provides a service');
  assert.equal(spareApp({ boot: 'auto', ingress: true, network: {}, host_network: true }), false, 'host network');
  assert.equal(spareApp({ boot: 'auto', ingress: true, network: {}, watchdog: true }), false, 'kept up by a watchdog');
  assert.equal(spareApp(undefined), false);
});
