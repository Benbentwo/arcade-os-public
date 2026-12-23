// Exercise the launcher settings script with simulated input and service responses.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const test = require('node:test');

test('settings navigation, password clearing and explicit activation', async () => {
  const elements = new Map();
  const document = {
    createElement: () => ({
      children: [],
      value: '',
      append(child) { this.children.push(child); },
      replaceChildren() { this.children.length = 0; },
      get firstElementChild() { return this.children[0]; },
      focus() { document.activeElement = this; },
      showModal() { this.open = true; },
      close() { this.open = false; }
    })
  };
  function $(id) {
    if (!elements.has(id)) elements.set(id, document.createElement());
    return elements.get(id);
  }
  const calls = [];
  const api = async (endpoint, data) => {
    if (endpoint === 'wifi') {
      if (data.action === 'scan') return {networks: ['<Home>']};
      assert.equal(data.ssid, '<Home>');
      assert.equal(data.password, 'q'.repeat(8));
      throw new Error();
    }
    if (data) calls.push(data.action);
    return {state: 'ready', current: '1.0.0', version: '2.0.0'};
  };
  let accept;
  const context = vm.createContext({
    document, $, api, inGame: false, page: 'settings', window: {},
    setInterval() {}, confirm(title, body, action) { accept = action; }
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../launcher/settings.js'), 'utf8'), context);
  await $('scan-wifi').onclick();
  assert.equal(document.activeElement.textContent, '<Home>');
  document.activeElement.onclick();
  assert.equal(context.moveWifiRow(1), true);
  for (let i = 0; i < 8; i++) document.activeElement.onclick();
  assert.equal($('wifi-password').value, 'q'.repeat(8));
  for (let i = 0; i < 3; i++) context.moveWifiRow(1);
  assert.equal(document.activeElement, $('wifi-connect'));
  await document.activeElement.onclick();
  assert.equal($('wifi-password').value, '');
  assert.match($('wifi-info').textContent, /Could not connect/);
  $('wifi-close').onclick();
  await context.refreshUpdate();
  assert.equal($('activate-update').hidden, false);
  $('activate-update').onclick();
  assert.deepEqual(calls, []);
  context.inGame = true;
  await accept();
  assert.deepEqual(calls, []);
  context.inGame = false;
  $('activate-update').onclick();
  await accept();
  assert.deepEqual(calls, ['activate']);
  assert.equal(vm.runInContext('installing', context), true);
});
