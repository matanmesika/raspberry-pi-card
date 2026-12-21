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
  assert.ok(!text.includes('shell_command.camera_clips_cleanup'));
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




test('nothing ticked still writes a script that says so', () => {
  const s = get('cleanupScript')({ cleanup: [] }, full());
  assert.equal(s.sequence.at(-1).alias, 'Nothing chosen');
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




test('legacy file options never create shell-command calls or deletion triggers', () => {
  for (const mode of ['auto','ask']) {
    const c = { ...base, cleanup: ['camera_clips','file_leftovers','tuya_restore','database'], leftover_files: mode };
    const script = get('cleanupScript')(c, full());
    assert.doesNotMatch(text(script), /shell_command|RPI_DELETE_LEFTOVERS/);
    assert.deepEqual(ids(get('healthParts')(c, 'events', full())), []);
    assert.match(text(script), /Retired operation/);
  }
});
test('file editor access and whole-dashboard save are absent', () => {
  const src = fs.readFileSync(path.join(__dirname, '../dist/raspberry-pi-card.js'), 'utf8');
  assert.doesNotMatch(src, /ingress_session|lovelace\/config\/save|fileEditor|installHelpers/);
});
test('old automatic setup is blocked for all config values', async () => {
  const deny=()=>{throw Error('Unexpected backend call');};
  const h={...full(),user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  for(const c of [{maintenance:true},{maintenance:true,manual_maintenance:false},{maintenance:true,manual_maintenance:true}]) {
    await assert.rejects(get('setupMaintenance')(h,c),/Manual Maintenance/);
    await assert.rejects(get('teardownMaintenance')(h,c),/Manual Maintenance/);
  }
});


test('RAM bulk stop only includes explicitly selected eligible apps', () => {
  const card = new (elements.get('raspberry-pi-card'))();
  card._apps = [{slug:'a',spare:true},{slug:'b',spare:true},{slug:'c',spare:false}];
  card._c = {};
  assert.equal(card._spareApps().length,0);
  card._c = {ram_apps:['b','c']};
  assert.deepEqual(card._spareApps().map(a=>a.slug),['b']);
});


test('cleanup schedules use Scheduler with no end time and no implicit weekdays', () => {
  const p = get('schedulePayload'), script = 'script.raspberry_pi_cleanup';
  const now = new Date('2026-12-19T21:10:00Z');
  const once = p({ time: '23:00', days: [] }, script, now, 'Asia/Jerusalem');
  assert.equal(once.repeat_type, 'single');
  assert.equal(once.start_date, '2026-12-20');
  assert.equal(once.timeslots[0].start, '23:00:00');
  assert.equal(once.timeslots[0].stop, undefined);
  assert.equal(once.timeslots[0].actions[0].service, script);
  assert.equal(once.timeslots[0].actions[0].service_data.weekly, true);
  assert.equal(once.tags[0], 'raspberry_pi_cleanup');
  const recurring = p({ time:'03:30', days:['fri','mon'] }, script, now, 'Asia/Jerusalem');
  assert.equal(recurring.repeat_type, 'repeat');
  assert.equal(JSON.stringify(recurring.weekdays), '["mon","fri"]');
  assert.equal(recurring.start_date, undefined);
  assert.throws(() => p({time:'25:00',days:[]},script), /Invalid/);
  const edited = p({time:'08:00',days:['fri'],item:{...once,entity_id:'switch.schedule_abc'}},script);
  assert.equal(edited.start_date, null);
  assert.equal(edited.entity_id, 'switch.schedule_abc');
});

test('manual schedule shows the selected time and clock format, and never edits jobs', () => {
  const card=new (elements.get('raspberry-pi-card'))();
  card.setConfig({maintenance:true,manual_maintenance:false,manual_cleanup_days:['fri'],manual_cleanup_time:'03:30',time_format:'12h'});
  card._hass={user:{is_admin:true}};
  card._c=card._config;
  assert.equal(card._config.manual_maintenance,true);
  assert.match(card._scheduleHtml(),/03:30 AM/);
  assert.doesNotMatch(card._scheduleHtml(),/data-sact="(?:add|save|edit|remove|migrate)"/);
  assert.equal(get('formatScheduleTime')('18:05','24h'),'18:05');
});


test('Scheduler listing only edits card-owned, single-slot cleanup actions', () => {
  const script = 'script.raspberry_pi_cleanup';
  const item = get('schedulePayload')({time:'03:30',days:['sun']},script);
  const valid = {...item,entity_id:'switch.schedule_1'};
  const wrong = {...item,tags:['unrelated']};
  const complex = {...item,timeslots:[...item.timeslots,...item.timeslots]};
  const results = get('ownedSchedules')([valid,wrong,complex],script);
  assert.equal(results.length,1);
  assert.equal(results[0].entity_id,valid.entity_id);
});

test('legacy migration never changes existing automation or scheduler jobs', async () => {
  const card=new (elements.get('raspberry-pi-card'))();
  const deny=()=>{throw Error('Unexpected backend call');};
  card.setConfig({maintenance:true,manual_maintenance:false});
  card._c=card._config; card._hass={user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  await card._migrateSchedules();
  await card._scheduleChange(deny);
  await card._readOwnSchedule(true);
  assert.match(card._scheduleHtml(),/Existing Scheduler jobs and automations are not changed/);
});


test('clock is flush below the active time button and follows its scroll container', () => {
  const sync = get('syncWheel');
  const container = {clientWidth: 300, clientLeft: 1, clientTop: 1, scrollLeft: 0, scrollTop: 0,
    getBoundingClientRect: () => ({left: 10, top: 20})};
  const pop = {parentElement: container, offsetParent: container, offsetWidth: 230, style: {}};
  const anchor = {getBoundingClientRect: () => ({left: 30, width: 100, bottom: 100 - container.scrollTop})};
  const root = {querySelector: s => s === '.wheel-pop' ? pop : anchor, querySelectorAll: () => []};
  sync(root);
  assert.equal(pop.style.top, '79px');
  assert.equal(pop.style.left, '0px');
  container.scrollTop = 45;
  sync(root);
  assert.equal(pop.style.top, '79px');
  anchor.getBoundingClientRect = () => ({left: 210, width: 100, bottom: 55});
  sync(root);
  assert.equal(pop.style.left, '70px');
});

test('manual schedule fields are always available with admin opt-in', () => {
  for(const config of [{maintenance:true},{maintenance:true,manual_maintenance:false}]) {
    const fields=get('editorSchema')({user:{is_admin:true}},config).find(s=>s.maintenance).schema;
    assert.ok(fields.some(f=>f.name==='manual_cleanup_days'));
    assert.ok(fields.some(f=>f.name==='manual_cleanup_time'));
    assert.ok(!fields.some(f=>f.name==='manual_maintenance'));
    assert.equal(get('manualSchedule')({manual_cleanup_time:'03:30',manual_cleanup_days:[]}),undefined);
  }
});


test('retired refresh and scheduler actions cannot write anything', async () => {
  const card=new (elements.get('raspberry-pi-card'))();
  const deny=()=>{throw Error('Unexpected backend call');};
  card.setConfig({maintenance:true});
  card._c=card._config; card._hass={user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  await card._refreshScheduleScript();
  for(const act of ['repair','add','save','remove','migrate','toggle']) await card._schedAction(act);
  assert.equal(card._draft,undefined);
});


test('manual export respects selected cleanup operations and can omit health automation', () => {
  const deny=()=>{throw Error('Unexpected backend call');};
  const h={...full(),user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  const result=get('maintenancePackage')(h,{maintenance:true,cleanup:['system_log','camera_clips'],alerts:false});
  assert.match(text(result.script),/system_log.clear/);
  assert.doesNotMatch(text(result.script),/recorder.purge|shell_command/);
  assert.equal(result.automation,undefined);
});


test('legacy apply and teardown cannot write even with admin permissions', async () => {
  const deny=()=>{throw Error('Unexpected backend call');};
  const editor=new (elements.get('raspberry-pi-card-editor'))();
  editor._render=()=>{};
  for(const admin of [false,true]) {
    editor._hass={user:{is_admin:admin},callApi:deny,callWS:deny,callService:deny};
    editor.setConfig({maintenance:true,manual_maintenance:false});
    assert.equal(editor._config.manual_maintenance,true);
    await editor._apply(true); await editor._apply(false);
  }
});


test('editor does not automatically apply backend writes on form changes', () => {
  const src=fs.readFileSync(path.join(__dirname,'../dist/raspberry-pi-card.js'),'utf8');
  const editor=src.slice(src.indexOf('class RaspberryPiCardEditor'),src.indexOf('RaspberryPiCard.setupMaintenance ='));
  assert.doesNotMatch(editor,/setTimeout\(.*_apply/);
  assert.doesNotMatch(editor,/Apply maintenance setup|Disable maintenance actions|_applyButton/);
  assert.match(editor,/this\._hass\?\.user\?\.is_admin !== true/);
});

test('maintenance tab is administrator-only even for a configured dashboard', () => {
  const c = new (elements.get('raspberry-pi-card'))();
  c._config = {maintenance:true};
  for (const u of [undefined, {is_admin:false}]) {
    c._hass={user:u};
    assert.ok(!c._sections().some(s=>s.id==='maintenance'));
    assert.equal(c._maintenance(),'');
    assert.equal(c._filesHtml(),'');
  }
  c._hass={user:{is_admin:true}};
  assert.ok(c._sections().some(s=>s.id==='maintenance'));
});

test('optional inventory is explicit, read-only, bounded and administrator-only', async () => {
  const c = new (elements.get('raspberry-pi-card'))();
  c._config={maintenance:true,cleanup:['file_inventory']}; c._render=()=>{};
  const calls=[];
  c._hass={user:{is_admin:false}, services:{local_file_maintenance:{scan_files:{}}}, callWS: async msg=>{
    calls.push(msg);return {count:51,page:msg.page,items:[{path:'<img src=x onerror=alert(1)>',why:'<unsafe>'}]};
  }};
  await c._readInventory(); assert.equal(calls.length,0);
  c._hass.user.is_admin=true;
  await c._readInventory('delete'); await c._readInventory('restore'); await c._readInventory('list',1);
  assert.equal(calls.length,0);
  await c._readInventory();
  assert.equal(calls[0].action,'scan'); assert.equal(calls[0].category,'All');
  assert.match(c._filesHtml(),/&lt;img/); assert.doesNotMatch(c._filesHtml(),/<img src=x/);
  await c._readInventory('list',1); await c._readInventory('list',2);
  assert.equal(calls.length,2); assert.equal(calls[1].action,'list'); assert.equal(calls[1].page,1);
  c._hass.user.is_admin=false; assert.equal(c._filesHtml(),'');
  await c._readInventory(); assert.equal(calls.length,2);
});

test('inventory absent without separately installed service; zero results never open sheet',async()=>{
  const c=new (elements.get('raspberry-pi-card'))();
  c._config={maintenance:true,cleanup:['file_inventory']}; c._render=()=>{};
  let calls=0;
  c._hass={user:{is_admin:true},services:{},callWS:async()=>{calls++;return {count:0,page:0,items:[]}}};
  await c._readInventory(); assert.equal(calls,0);
  c._hass.services.local_file_maintenance={scan_files:{}};
  await c._readInventory(); assert.equal(calls,1); assert.equal(c._filesHtml(),'');
  c._openSheet('files'); assert.equal(c._sheet,undefined);
});

test('pending scan result is discarded on administrator session change',async()=>{
  const c=new (elements.get('raspberry-pi-card'))();
  c._config={maintenance:true,cleanup:['file_inventory']}; c._c={}; c._render=()=>{}; c._build=()=>{c._built=true};
  c._loadInfo=()=>{}; c._readOwnSchedule=()=>{}; c._changed=()=>true;
  let resolve;
  c._hass={user:{id:'a',is_admin:true},states:{},services:{local_file_maintenance:{scan_files:{}}},callWS:()=>new Promise(r=>resolve=r)};
  const pending=c._readInventory();
  c.hass={...c._hass,user:{id:'b',is_admin:false}};
  resolve({count:1,page:0,items:[{path:'private'}]}); await pending;
  assert.equal(c._inventory,undefined);assert.equal(c._filesHtml(),'');
});

test('file inventory is an opt-in cleanup step only with the separate service', async () => {
  const available = {...hass, user:{is_admin:true}, services:{...hass.services,local_file_maintenance:{scan_files:{}}}};
  assert.ok(!get('cleanupOptions')(hass).some(o=>o.value==='file_inventory'));
  assert.ok(get('cleanupOptions')(available).some(o=>o.value==='file_inventory'));
  assert.doesNotMatch(text(get('cleanupScript')({cleanup:['file_inventory']},hass)),/local_file_maintenance/);
  assert.doesNotMatch(text(get('cleanupScript')({cleanup:['database']},available)),/local_file_maintenance/);
  const script = get('cleanupScript')({cleanup:['file_inventory']},available);
  assert.equal(script.sequence.filter(x=>x.action==='local_file_maintenance.scan_files').length,1);
  assert.doesNotMatch(text(script),/shell_command|restore_missing_tuya|delete_files/);
  const card=new (elements.get('raspberry-pi-card'))();
  card._hass={...available,callWS:async()=>{}};
  card._config={maintenance:true,cleanup:[]};
  assert.ok(!card._inventoryAvailable());
  card._config.cleanup=['file_inventory'];
  assert.ok(card._inventoryAvailable());
});

test('manual export is read-only, administrator-only and matches the selected actions', () => {
  const deny = () => { throw Error('Export must not contact the backend'); };
  const h={...full(),user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  const c={maintenance:true,cleanup:['system_log','camera_clips'],alerts:true,notify:[]};
  const pkg=get('maintenancePackage')(h,c);
  assert.deepEqual(Object.keys(pkg.script),['raspberry_pi_cleanup']);
  assert.equal(pkg.automation.length,1);
  assert.equal(pkg.automation[0].id,'raspberry_pi_health');
  assert.match(text(pkg),/system_log.clear/);
  assert.doesNotMatch(text(pkg),/recorder.purge|shell_command|delete_files/);
  assert.deepEqual(JSON.parse(get('maintenancePackageText')(h,c).split('\n').filter(x=>!x.startsWith('#')).join('\n')),JSON.parse(text(pkg)));
  assert.equal(get('maintenancePackage')(h,{...c,alerts:false}).automation,undefined);
  assert.throws(()=>get('maintenancePackage')({...h,user:{is_admin:false}},c),/administrator/);
  assert.throws(()=>get('maintenancePackage')(h,{...c,maintenance:false}),/enabled Maintenance/);
});

test('inventory category switch includes protected entries and keeps total after empty filter', async () => {
  const c = new (elements.get('raspberry-pi-card'))();
  c._config={maintenance:true,cleanup:['file_inventory']}; c._render=()=>{};
  const calls=[];
  c._hass={user:{is_admin:true},services:{local_file_maintenance:{scan_files:{}}},callWS:async msg=>{
    calls.push(msg);
    return {count:msg.category==='Video'?0:1,page:0,items:msg.category==='Video'?[]:[{path:'/config/new.yaml',category:'Files',eligible:false,reason:'Protected'}]};
  }};
  await c._readInventory();
  assert.equal(c._inventoryTotal,1);
  assert.match(c._filesHtml(),/new.yaml/);
  await c._readInventory('list',0,'Video');
  assert.equal(c._inventoryTotal,1);
  assert.match(c._filesHtml(),/No findings in this category/);
  await c._readInventory('list',0,'All');
  assert.equal(calls.at(-1).category,'All');
  await c._readInventory('list',0,'Quarantine');
  assert.equal(calls.length,3);
});

test('manual native schedule is optional and uses the same script and automation', () => {
  const h={...full(),user:{is_admin:true}};
  const c={maintenance:true,manual_maintenance:true,cleanup:['database'],alerts:false,manual_cleanup_days:['mon','fri','invalid'],manual_cleanup_time:'03:45:00'};
  const pkg=get('maintenancePackage')(h,c);
  assert.equal(pkg.automation.length,1);
  assert.equal(pkg.automation[0].triggers.length,1);
  assert.equal(pkg.automation[0].triggers[0].at,'03:45:00');
  assert.deepEqual(JSON.parse(text(pkg.automation[0].triggers[0].weekday)),['mon','fri']);
  assert.match(text(pkg.automation),/script.raspberry_pi_cleanup/);
  assert.doesNotMatch(text(pkg),/scheduler\.|local_file_maintenance|shell_command/);
  assert.equal(get('maintenancePackage')(h,{...c,manual_cleanup_days:[]}).automation,undefined);
  assert.equal(get('maintenancePackage')(h,{...c,manual_cleanup_time:'25:00'}).automation,undefined);
  assert.equal(get('maintenancePackage')(h,{...c,alerts:true}).automation.length,1);
  const yaml=get('maintenanceYamlText')(h,c);
  assert.match(yaml,/^script:\n  raspberry_pi_cleanup:/m);
  assert.match(yaml,/at: "03:45:00"/);
});

test('manual mode prevents automatic configuration changes and scheduler writes', async () => {
  const deny=()=>{throw Error('Backend write not allowed');};
  const h={user:{is_admin:true},states:{},services:{},callApi:deny,callWS:deny,callService:deny};
  const c={maintenance:true,manual_maintenance:true};
  await assert.rejects(get('setupMaintenance')(h,c),/Manual Maintenance/);
  await assert.rejects(get('teardownMaintenance')(h,c),/Manual Maintenance/);
  const card=new (elements.get('raspberry-pi-card'))();
  card._hass=h; card._config=c; card._c=c;
  await card._readOwnSchedule(true);
  await card._schedAction('add');
  assert.equal(card._draft,undefined);
  assert.match(card._scheduleHtml(),/Manual YAML mode/);
});

test('maintenance editor is admin opt-in; no configuration writes before explicit enabling', async () => {
  const schema = get('editorSchema');
  const section = s => s.find(x=>x.name==='section').selector.select.options;
  const admin = {user:{is_admin:true}}, regular={user:{is_admin:false}};
  assert.ok(schema(admin,{}).some(x=>x.name==='maintenance'));
  assert.ok(!schema(admin,{}).some(x=>x.maintenance));
  assert.ok(!section(schema(admin,{})).some(x=>x.value==='maintenance'));
  assert.ok(schema(admin,{maintenance:true}).some(x=>x.maintenance));
  assert.ok(section(schema(admin,{maintenance:true})).some(x=>x.value==='maintenance'));
  assert.ok(!schema(regular,{maintenance:true,manual_maintenance:true}).some(x=>x.maintenance||x.name==='maintenance'));
  assert.ok(!section(schema(regular,{maintenance:true})).some(x=>x.value==='maintenance'));
  const h={...admin,callApi:()=>{throw Error('unexpected request');}};
  await assert.rejects(get('setupMaintenance')(h,{}),/Manual Maintenance/);
});

test('maintenance handlers are unavailable without both admin and explicit opt-in', async () => {
  const card=new (elements.get('raspberry-pi-card'))();
  const deny=()=>{throw Error('Unexpected backend call');};
  card._render=()=>{};
  for (const [admin,enabled] of [[true,false],[false,true],[false,false]]) {
    card._hass={user:{is_admin:admin},callApi:deny,callWS:deny,callService:deny};
    card._config={maintenance:enabled}; card._c=card._config;
    card._sheet='health';
    assert.equal(card._sheetHtml(),'');
    card._sheet=undefined;
    card._openSheet('health');assert.equal(card._sheet,undefined);
    await card._findProblems(true);
    await card._cleanup('script.raspberry_pi_cleanup');
    await card._fix('disable','sensor.example');
    await card._appTap('all');
    await card._scheduleChange(deny);
    assert.equal(card._fixArmed,undefined);
  }
});

test('manual setup and optional GitHub guidance are visible only for administrator opt-in', () => {
  const editor=new (elements.get('raspberry-pi-card-editor'))();
  for (const key of ['_extras','_applyButton','_scriptCopyButton','_automationCopyButton','_yamlBox','_manualLink','_advancedLink','_advancedNote','_downloads','_configCopyButton','_advancedScriptLink']) editor[key]={style:{}};
  for(const [admin,enabled] of [[false,false],[false,true],[true,false],[true,true]]) {
    editor._hass={user:{is_admin:admin}};
    editor._config={maintenance:enabled};
    editor._renderExtras();
    assert.equal(editor._advancedLink.style.display,admin&&enabled?'block':'none');
    assert.equal(editor._advancedNote.style.display,admin&&enabled?'block':'none');
    assert.equal(editor._downloads.style.display,admin&&enabled?'block':'none');
    assert.equal(editor._advancedScriptLink.style.display,admin&&enabled?'block':'none');
    assert.equal(editor._configCopyButton.disabled,!(admin&&enabled));
    assert.equal(editor._scriptCopyButton.disabled,!(admin&&enabled));
    assert.equal(editor._automationCopyButton.disabled,!(admin&&enabled));
  }
});


test('configuration export is safe, merge-only and read-only', () => {
  const deny=()=>{throw Error('No backend calls allowed');};
  const h={...full(),user:{is_admin:true},callApi:deny,callWS:deny,callService:deny};
  const c={maintenance:true,manual_maintenance:true,cleanup:['database','backups','file_inventory']};
  const f=get('maintenanceConfigYamlText');
  const yaml=f(h,c);
  assert.match(yaml,/^# script: !include scripts.yaml$/m);
  assert.match(yaml,/^# automation: !include automations.yaml$/m);
  assert.ok(yaml.split('\n').every(line=>!line.trim()||line.startsWith('#')));
  assert.match(yaml,/NOT a complete file/);
  assert.match(yaml,/Existing standard includes need no new/);
  assert.match(yaml,/Never duplicate a top-level key/);
  assert.match(yaml,/Backup retention is managed/);
  assert.match(yaml,/no integration is installed/);
  assert.doesNotMatch(yaml,/^\s*(script|automation|shell_command|local_file_maintenance):/m);
  assert.doesNotMatch(f(h,{...c,cleanup:['database']}),/Backup retention is managed|already-installed compatible/);
  assert.throws(()=>f({...h,user:{is_admin:false}},c),/administrator/);
  assert.throws(()=>f(h,{...c,maintenance:false}),/administrator/);
  assert.match(get('ADVANCED_TOOL_URL'),/^https:\/\/github\.com\/matanmesika\/raspberry-pi-card\/blob\/[a-f0-9]{40}\/advanced-maintenance\/raspberry_pi_advanced\.py$/);
});

test('copy handlers reject non-admin and unselected maintenance', async () => {
  const editor=new (elements.get('raspberry-pi-card-editor'))();
  editor._render=()=>{throw Error('No handler work expected');};
  for (const [admin,enabled] of [[false,true],[true,false],[false,false]]) {
    editor._hass={user:{is_admin:admin}};
    editor._config={maintenance:enabled};
    await editor._copyMaintenance('configuration');
    await editor._copyMaintenance('script');
    await editor._copyMaintenance('automation');
    await editor._copyMaintenance('advanced');
  }
});

test('clipboard snippets fit the individual UI editors and have no download handler', async () => {
  const h={...full(),user:{is_admin:true},callApi:()=>{throw Error('no backend calls');},callWS:()=>{throw Error('no backend calls');}};
  const c={maintenance:true,manual_maintenance:true,cleanup:['database'],alerts:false,manual_cleanup_days:['fri'],manual_cleanup_time:'03:30'};
  const f=get('maintenanceYamlText');
  const script=f(h,c,'script'), auto=f(h,c,'automation');
  assert.match(script,/^alias: "Raspberry Pi Cleanup"$/m);
  assert.match(script,/^sequence:/m);
  assert.doesNotMatch(script,/^script:|^automation:|^raspberry_pi_cleanup:|raspberry_pi_health/m);
  assert.match(auto,/^alias:/m);
  assert.match(auto,/^triggers:/m);
  assert.match(auto,/^actions:/m);
  assert.doesNotMatch(auto,/^id:|^-/m);
  assert.doesNotMatch(auto,/^automation:|^script:|^raspberry_pi_cleanup:/m);
  assert.match(f(h,{...c,manual_cleanup_days:[]},'automation'),/# No automation is needed/);
  assert.throws(()=>f({...h,user:{is_admin:false}},c,'script'),/administrator/);
  const editor=new (elements.get('raspberry-pi-card-editor'))();
  editor._hass=h; editor._config=c; editor._render=()=>{};
  editor._yamlBox={style:{},focus(){},select(){}};
  const copies=[];
  context.navigator={clipboard:{writeText:async value=>copies.push(value)}};
  for (const kind of ['script','automation','configuration']) await editor._copyMaintenance(kind);
  assert.equal(copies.length,3);
  assert.equal(copies[0],script);
  assert.equal(copies[1],auto);
  assert.equal(copies[2],get('maintenanceConfigYamlText')(h,c));
  assert.equal(typeof editor._downloadMaintenance,'undefined');
  await editor._copyMaintenance('package');
  assert.equal(copies.length,3);
});

test('YAML UI never offers a Python source copy, and preserves existing script name', async () => {
  const src=fs.readFileSync(path.join(__dirname,'../dist/raspberry-pi-card.js'),'utf8');
  assert.doesNotMatch(src,/Copy Script \(\.py\)|_advancedCopyButton|ADVANCED_TOOL_SOURCE/);
  assert.match(src,/textContent = 'Copy Script'/);
  assert.match(src,/textContent = 'Copy Automation'/);
  assert.match(src,/textContent = 'Copy Configuration'/);
  const h={...full(),user:{is_admin:true}};
  h.states['script.raspberry_pi_cleanup']={attributes:{friendly_name:'System - Clean Up'}};
  const c={maintenance:true,cleanup:['database'],alerts:false};
  assert.match(get('maintenanceYamlText')(h,c,'script'),/^alias: "System - Clean Up"$/m);
  const editor=new (elements.get('raspberry-pi-card-editor'))();
  editor._hass=h; editor._config=c; editor._render=()=>{};
  editor._yamlBox={style:{},focus(){},select(){}};
  let calls=0;
  context.navigator={clipboard:{writeText:async ()=>calls++}};
  await editor._copyMaintenance('advanced');
  await editor._copyMaintenance('automation');
  assert.equal(calls,0);
  assert.match(editor._result,/No automation is required/);
  context.navigator={clipboard:{writeText:async()=>{throw Error('Clipboard unavailable');}}};
  await editor._copyMaintenance('script');
  assert.match(editor._result,/Ready to copy manually.*Scripts/);
  assert.match(editor._yamlBox.value,/^sequence:/m);
});

test('production source cannot write HA maintenance configuration or scheduler jobs', () => {
  const src=fs.readFileSync(path.join(__dirname,'../dist/raspberry-pi-card.js'),'utf8');
  assert.doesNotMatch(src,/callApi\(['"](?:POST|DELETE|PUT|PATCH)['"]\s*,\s*[^\n]*(?:config\/script\/config|config\/automation\/config)/);
  assert.doesNotMatch(src,/backup\/config\/update/);
  assert.doesNotMatch(src,/callService\(['"]scheduler['"]/);
  assert.doesNotMatch(src,/Apply maintenance setup|Disable maintenance actions/);
  const h={...full(),user:{is_admin:true}};
  assert.match(get('maintenanceConfigYamlText')(h,{maintenance:true,cleanup:['backups'],keep_backups:7}),/Selected copies: 7/);
});

test('single UI script includes only selected advanced operations and explicit confirmation', () => {
  const h={...full(),user:{is_admin:true},services:{...full().services,local_file_maintenance:{scan_files:{},manage_selected:{},restore_missing_tuya:{}}}};
  const c={maintenance:true,alerts:false,cleanup:['database','file_quarantine','file_restore','file_delete','file_retention','tuya_restore'],media_types:['video','image'],retention_days:12,retention_enabled:true};
  const script=get('maintenancePackage')(h,c).script.raspberry_pi_cleanup;
  const branches=script.sequence.filter(x=>x.then?.[0]?.then?.[0]?.action?.startsWith('local_file_maintenance.'));
  assert.equal(branches.length,5);
  for(const branch of branches) assert.match(text(branch),/confirm \| default\(false\) is sameas true/);
  const retention=branches.find(x=>x.then[0].then[0].data?.operation==='set_retention').then[0].then[0].data;
  assert.equal(retention.days,12); assert.equal(retention.enabled,true);
  assert.deepEqual(JSON.parse(JSON.stringify(retention.media_types)),['video','image']);
  assert.ok(script.sequence.some(x=>x.action==='local_file_maintenance.scan_files'));
  assert.ok(!script.sequence.some(x=>x.action==='local_file_maintenance.manage_selected'));
  assert.doesNotMatch(text(script),/shell_command/);
  const subset=get('maintenancePackage')(h,{...c,cleanup:['file_restore']}).script.raspberry_pi_cleanup;
  assert.match(text(subset),/"operation":"restore"/);
  assert.doesNotMatch(text(subset),/"operation":"(?:delete|quarantine|set_retention)"|restore_missing_tuya/);
  assert.throws(()=>get('maintenancePackage')({...h,services:{}},c),/service unavailable/);
  assert.throws(()=>get('maintenancePackage')(h,{...c,media_types:[]}),/Select at least one media type/);
  const off=get('maintenancePackage')(h,{...c,cleanup:['file_retention'],retention_enabled:false}).script.raspberry_pi_cleanup;
  assert.match(text(off),/"enabled":false/);
});

test('advanced selection and retention parameter require available backend and administrator opt-in', () => {
  const h={user:{is_admin:true},services:{local_file_maintenance:{scan_files:{},manage_selected:{},restore_missing_tuya:{}}}};
  const c={maintenance:true,cleanup:['file_retention']};
  const fields=get('editorSchema')(h,c).find(x=>x.maintenance).schema;
  assert.ok(fields.some(x=>x.name==='retention_days'));
  assert.ok(fields.some(x=>x.name==='retention_enabled'));
  assert.ok(fields.some(x=>x.name==='media_types'));
  assert.ok(get('cleanupOptions')(h).some(x=>x.value==='file_delete'));
  assert.ok(!get('cleanupOptions')({services:{}}).some(x=>x.value==='file_delete'));
  assert.ok(!get('editorSchema')({user:{is_admin:false}},c).some(x=>x.maintenance));
});

test('advanced file actions use the single installed script and require explicit confirmation', async () => {
  const card=new (elements.get('raspberry-pi-card'))();
  const calls=[];
  const config={maintenance:true,cleanup:['file_quarantine','file_restore','file_delete'],media_types:['video']};
  const h={...full(),user:{is_admin:true},services:{...full().services,script:{raspberry_pi_cleanup:{}},local_file_maintenance:{scan_files:{},manage_selected:{}}}};
  const current=get('maintenancePackage')(h,config).script.raspberry_pi_cleanup;
  card.setConfig(config);card._c=card._config;card._render=()=>{};
  card._hass={...h,callApi:async()=>current,callService:async(...a)=>calls.push(a)};
  card._inventory={items:[{id:'abc',eligible:true,directory:false}]};card._inventoryCategory='Quarantine';
  card._selectedFiles=new Set(['abc']);card._readInventory=async()=>{};
  context.window.confirm=()=>false;
  await card._runAdvanced('delete');
  assert.equal(calls.length,0);
  context.window.confirm=()=>true;
  await card._runAdvanced('quarantine'); // may not act on quarantine
  assert.equal(calls.length,0);
  await card._runAdvanced('delete');
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],'script');assert.equal(calls[0][1],'raspberry_pi_cleanup');
  assert.equal(calls[0][2].only,'delete');assert.equal(calls[0][2].confirm,true);
  card._selectedFiles=new Set(['abc']);
  card._hass.user.is_admin=false;
  await card._runAdvanced('delete');
  assert.equal(calls.length,1);
});
