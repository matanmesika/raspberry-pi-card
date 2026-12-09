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

// ---------- 1.23.0: one setup for the system events (Tuya Local, leftover files, the Delete button) ----------
const full = (extra = {}) => ({
  ...hass,
  entities: { ...hass.entities, 'update.tuya_local_update': { entity_id: 'update.tuya_local_update', platform: 'marketplace' }, ...(extra.entities ?? {}) },
  services: { ...hass.services, shell_command: { camera_clips_cleanup: {}, tuya_local_custom_sync: {}, leftover_scan: {}, leftover_clean: {} }, notify: extra.notify ?? {} },
});
const base = { cleanup_script: 'script.raspberry_pi_cleanup', cleanup: ['database', 'tuya_restore', 'file_leftovers'] };
const ids = (p) => JSON.parse(JSON.stringify(p.triggers.map((t) => t.id)));

test('events: Tuya Local after a start and after its update, leftovers after a removal, the Delete button when asking', () => {
  const p = get('healthParts')(base, 'events', full());
  assert.deepEqual(ids(p), ['rpi_ev_tuya_start', 'rpi_ev_tuya_update', 'rpi_ev_removed', 'rpi_ev_files_delete']);
  assert.equal(p.triggers[1].entity_id, 'update.tuya_local_update');
  assert.equal(p.triggers[3].event_data.action, 'RPI_DELETE_LEFTOVERS');
  const removed = p.branch.sequence[0].choose.find((x) => x.conditions[0].id === 'rpi_ev_removed');
  assert.equal(removed.sequence[0].target.entity_id, 'script.raspberry_pi_leftover_wait', 'a removal (re)starts the wait script');
});

test('events: the update entity is found whatever it is called (HACS or the Marketplace), and is optional', () => {
  const h = full(); delete h.entities['update.tuya_local_update'];
  h.entities['update.tuya_local_hacs'] = { entity_id: 'update.tuya_local_hacs', platform: 'hacs' };
  assert.equal(get('healthParts')(base, 'events', h).triggers[1].entity_id, 'update.tuya_local_hacs');
  delete h.entities['update.tuya_local_hacs'];
  assert.deepEqual(ids(get('healthParts')(base, 'events', h)), ['rpi_ev_tuya_start', 'rpi_ev_removed', 'rpi_ev_files_delete']);
});

test('events: nothing for options that are not ticked or commands this system does not have', () => {
  assert.deepEqual(ids(get('healthParts')({ ...base, cleanup: ['database'] }, 'events', full())), []);
  assert.deepEqual(ids(get('healthParts')(base, 'events', hass)), [], 'no shell commands loaded');
  assert.deepEqual(ids(get('healthParts')({ ...base, leftover_files: 'auto' }, 'events', full())), ['rpi_ev_tuya_start', 'rpi_ev_tuya_update', 'rpi_ev_removed'], 'auto: no Delete button');
});

test('the three parts replace only themselves in the automation', () => {
  const c = { ...get('detectSensors')(hass), ...base, cleanup_schedules: [{ days: ['fri'], time: '03:30', enabled: true }] };
  const merge = get('mergeParts'), hp = get('healthParts'), h = full();
  let a = { alias: 'x', triggers: [{ trigger: 'state', entity_id: 'light.mine', id: 'mine' }], actions: [] };
  for (const k of ['alerts', 'cleanup', 'events']) a = merge(a, hp(c, k, h), k);
  const all = ids(a);
  a = merge(a, hp(c, 'events', h), 'events'); // again: no doubles
  assert.deepEqual(ids(a), all);
  a = merge(a, { triggers: [] }, 'events');
  assert.ok(ids(a).includes('mine') && ids(a).includes('rpi_power_low') && ids(a).includes('rpi_weekly_cleanup'));
  assert.ok(!ids(a).some((x) => x.startsWith('rpi_ev_')));
  assert.equal(a.actions[0].choose.length, 2);
});

const text = (o) => JSON.stringify(o);
const weeklyFiles = (s) => s.sequence.find((x) => /^Removed apps/.test(x.alias ?? ''));

test('leftover files, ask (the default): the scheduled cleanup scans and asks, deleting only on the Delete button', () => {
  const s = get('cleanupScript')(base, full({ notify: { mobile_app_pixel: {} } }));
  assert.ok(!text(weeklyFiles(s)).includes('shell_command.leftover_clean'), 'the scheduled run never deletes');
  assert.ok(!text(weeklyFiles(s)).includes('"stop"'), 'a failed scan does not stop the rest of the cleanup');
  const del = s.sequence.find((x) => /Delete the leftover files only/.test(x.alias ?? ''));
  assert.ok(text(del).includes('shell_command.leftover_clean'));
  for (const o of ['tuya', 'files_scan', 'files_clean']) assert.ok(text(s.sequence.slice(0, 4)).includes(`== '${o}'`), o);
});

test('leftover files, auto: the scheduled cleanup deletes by itself', () => {
  const s = get('cleanupScript')({ ...base, leftover_files: 'auto' }, full());
  assert.ok(text(weeklyFiles(s)).includes('shell_command.leftover_clean'));
});

test('the Delete button goes to a phone that can show it; anyone else is sent to the card', () => {
  const ph = full({ notify: { mobile_app_pixel: {} } }); ph.states = { ...ph.states, 'notify.pixel': { state: 'x', attributes: {} } };
  const withPhone = text(get('cleanupScript')({ ...base, notify: 'notify.pixel' }, ph));
  assert.ok(withPhone.includes('notify.mobile_app_pixel') && withPhone.includes('RPI_DELETE_LEFTOVERS'));
  const otherNotify = text(get('cleanupScript')({ ...base, notify: 'notify.telegram' }, full()));
  assert.ok(!otherNotify.includes('RPI_DELETE_LEFTOVERS') && otherNotify.includes('Delete all'));
  const none = text(get('cleanupScript')(base, full()));
  assert.ok(none.includes('persistent_notification.create') && none.includes('Delete all'));
  // A phone renamed in Home Assistant: found through its device name.
  const h = full({ notify: { mobile_app_matans_iphone: {} }, entities: { 'notify.phone': { entity_id: 'notify.phone', platform: 'mobile_app', device_id: 'd1' } } });
  h.devices = { d1: { name: "Matan's iPhone" } }; h.states = { ...h.states, 'notify.phone': { state: 'x', attributes: {} } };
  assert.equal(get('actionNotify')({ notify: 'notify.phone' }, h), 'mobile_app_matans_iphone');
});

test('nothing ticked still writes a script that says so', () => {
  const s = get('cleanupScript')({ cleanup: [] }, full());
  assert.equal(s.sequence.at(-1).alias, 'Nothing chosen');
});

test('Tuya Local: every config the devices use by default, only your folder when chosen', () => {
  const step = (c) => get('cleanupScript')({ ...base, ...c }, full()).sequence.find((x) => /Tuya Local only/.test(x.alias ?? '')).then[1];
  assert.equal(step({}).data.scope, '');
  assert.equal(step({ tuya_restore_scope: 'folder' }).data.scope, '--folder-only');
  assert.match(get('HELPERS')[0].commands.tuya_local_custom_sync, /\{\{ scope \| default\(''\) \}\}/);
  for (const k of ['tuya', 'leftover']) assert.ok(get('HELPER_FILES')[k].includes(get('HELPER_MARK')), `${k}: marked, so the card can bring it up to date`);
});

test('the automation and the scripts are named "System - …" and what they do, and keep a name you chose', () => {
  const name = get('ownAlias'), mine = get('cardAlias');
  assert.equal(name({ _board: 'Raspberry Pi 5' }, { alerts: true, cleanup: true, events: true }), 'System - Maintenance & Monitor & Notifications');
  assert.equal(name({ name: 'Home Server' }, { alerts: true }), 'System - Monitor & Notifications', 'the card title does not name them');
  assert.equal(name({}, { events: true }), 'System - Maintenance & Notifications');
  assert.equal(get('cleanupScript')({ cleanup: [] }, hass).alias, 'System - Clean Up');
  assert.equal(get('leftoverWaitScript')({ cleanup_script: 'script.x' }).alias, 'System - Leftover Check');
  for (const a of [undefined, 'System - Raspberry Pi', 'System - Maintenance, Monitor & Notifications', 'System - Maintenance & Monitor & Notifications', 'System - Monitor & Notifications']) assert.ok(mine(a), String(a));
  assert.ok(!mine('My Pi stuff'), 'a name you chose yourself is kept');
  assert.ok(mine('Raspberry Pi 5 - Maintenance & Monitor & Notifications'), 'the old board name is renamed');
});

test('opening the card renames what it made before to "System - …" and keeps names of your own', async () => {
  const store = {
    'config/automation/config/raspberry_pi_health': { alias: 'Raspberry Pi 5 - Maintenance & Monitor & Notifications', triggers: [{ id: 'rpi_temp_high' }, { id: 'rpi_weekly_cleanup' }, { id: 'rpi_ev_removed' }] },
    'config/script/config/raspberry_pi_leftover_wait': { alias: 'Raspberry Pi 5 - Leftover Check', sequence: [] },
  };
  const posted = {};
  const h = { callApi: async (m, url, body) => { if (m === 'GET') { if (!store[url]) throw new Error('404'); return JSON.parse(JSON.stringify(store[url])); } posted[url] = body; } };
  await get('renameOwn')(h, {});
  assert.equal(posted['config/automation/config/raspberry_pi_health'].alias, 'System - Maintenance & Monitor & Notifications');
  assert.equal(posted['config/script/config/raspberry_pi_leftover_wait'].alias, 'System - Leftover Check');
  store['config/automation/config/raspberry_pi_health'].alias = 'My own name';
  delete posted['config/automation/config/raspberry_pi_health'];
  await get('renameOwn')(h, {});
  assert.equal(posted['config/automation/config/raspberry_pi_health'], undefined, 'your own name is kept');
});

test('messages go to every target chosen: phones, notify services, all phones or Home Assistant notifications', () => {
  const h = { ...full({ notify: { mobile_app_a: {}, telegram: {} } }) };
  h.states = { ...h.states, 'notify.a': { state: 'x', attributes: {} }, 'notify.b': { state: 'x', attributes: {} } };
  h.entities = { ...h.entities, 'notify.a': { entity_id: 'notify.a', platform: 'mobile_app' }, 'notify.b': { entity_id: 'notify.b', platform: 'mobile_app' } };
  const t = (n) => JSON.parse(JSON.stringify(get('targetsOf')({ notify: n }, h)));
  assert.deepEqual(t(['notify.a', 'notify.telegram']), ['notify.a', 'notify.telegram']);
  assert.deepEqual(t(['all_phones']), ['notify.a', 'notify.b']);
  assert.deepEqual(t(['notify.gone']), ['persistent_notification'], 'a removed phone: Home Assistant notifications');
  assert.deepEqual(t(undefined), ['persistent_notification']);
  const send = JSON.stringify(get('sendTo')({ notify: ['notify.a', 'notify.telegram', 'persistent_notification'] }, h, 'T', 'M', 'x'));
  assert.ok(send.includes('"entity_id":"notify.a"') && send.includes('"action":"notify.telegram"') && send.includes('persistent_notification.create'));
  const alerts = get('healthParts')({ ...get('detectSensors')(hass), notify: ['notify.a', 'notify.b'] }, 'alerts', h);
  assert.ok(JSON.stringify(alerts).includes('notify.b'), 'alerts go to all of them');
});

test('the full cleanup sends one message when it starts and one when it ends, and its steps stay quiet', () => {
  const ph = full({ notify: { mobile_app_pixel: {} } }); ph.states = { ...ph.states, 'notify.pixel': { state: 'x', attributes: {} } };
  const s = get('cleanupScript')({ ...base, cleanup: ['database', 'system_log', 'camera_clips', 'tuya_restore', 'file_leftovers', 'leftovers'], notify: 'notify.pixel' }, ph);
  const startAt = s.sequence.findIndex((x) => /^Start:/.test(x.alias ?? ''));
  const start = s.sequence[startAt + 1], end = s.sequence.at(-1);
  assert.ok(startAt > 0 && /^End:/.test(end.alias));
  assert.match(text(start), /The system cleanup started.\\nSteps: Database · System log · Camera videos · Tuya Local · Leftover files · Leftover entities/);
  const msg = end.sequence[0].data.message;
  assert.equal(msg.split('\n').length, 2, 'a sentence, then the results on one line');
  assert.ok(msg.includes('Videos deleted') && msg.includes('Files to delete') && msg.includes("join(' · ')"));
  assert.equal(start.sequence[0].data.data.tag, end.sequence[0].data.data.tag, 'the end replaces the start on the phone');
  assert.ok(text(end).includes('RPI_DELETE_LEFTOVERS'), 'the Delete button rides on the summary');
  // The steps of the full run send nothing of their own; only the summary talks.
  const mid = text(s.sequence.slice(startAt + 2, -1));
  assert.ok(!mid.includes('notify.mobile_app_pixel'), 'no message in the middle');
  // Single jobs still tell their own result.
  const single = text(s.sequence.find((x) => /Leftover file scan only/.test(x.alias ?? '')));
  assert.ok(single.includes('notify.mobile_app_pixel'));
});

test('old backup copies are part of the leftover scan the card installs', () => {
  const py = fs.readFileSync(path.join(__dirname, '../helpers/leftover_cleanup.py'), 'utf8');
  assert.equal(get('HELPER_FILES').leftover, py, 'the card carries the same helper as the repo');
  assert.match(py, /BACKUP_DAYS = 7/);
  assert.match(py, /MEDIA = Path/); assert.match(py, /SHARE = Path/);
});

test('leftover file messages open the list in the app, and what was deleted is kept with every path', () => {
  const ph = full({ notify: { mobile_app_pixel: {} } }); ph.states = { ...ph.states, 'notify.pixel': { state: 'x', attributes: {} } };
  const build = (extra) => get('cleanupScript')({ ...base, cleanup: ['file_leftovers'], notify: 'notify.pixel', ...extra }, ph);
  const before = context.location;
  context.location = { pathname: '/mesika-dashboard/it' };
  try {
    const s = build({});
    const scanOnly = s.sequence.find((x) => /Leftover file scan only/.test(x.alias ?? ''));
    const msg = JSON.stringify(scanOnly);
    assert.ok(msg.includes('"url":"/mesika-dashboard/it?card=raspberry-pi-card&sheet=files"') && msg.includes('"clickAction"'), 'tapping opens the list on the Clean up button');
    assert.ok(msg.includes('RPI_DELETE_LEFTOVERS'), 'the Delete button stays');
    const cleanOnly = text(s.sequence.find((x) => /Delete the leftover files only/.test(x.alias ?? '')));
    assert.ok(cleanOnly.includes('leftover_cleanup_deleted') && cleanOnly.includes('{{ cleaned.message }}'), 'what was deleted is kept');
    assert.ok(cleanOnly.includes('sheet=files'));
    context.location = { pathname: '/config/lovelace/dashboards' };
    assert.ok(!text(build({})).includes('sheet=files'), 'never a link to a Settings page');
  } finally { context.location = before; }
  const d = get('deletedOf')({ message: 'Deleted 2 item(s), freed 1.4 MB.\n• custom_components/old\n• /media/frigate\nUnused app images: done.', created_at: '2026-12-09T13:00:00Z' });
  assert.deepEqual(JSON.parse(JSON.stringify(d.paths)), ['/config/custom_components/old', '/media/frigate']);
  assert.equal(get('deletedOf')({ message: 'Deleted 0 item(s), freed 0 MB.' }), undefined);
});
