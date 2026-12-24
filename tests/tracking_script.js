// Runs docs/google_apps_script_device_telemetry.gs with a small imitation of Google Sheets. See test_tracking_script.py.
const assert = require('assert');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const TOKEN = 'write-token', KEY = 'read-key';
const source = fs.readFileSync(path.join(__dirname, '..', 'docs', 'google_apps_script_device_telemetry.gs'), 'utf8')
  .replace('PUT_A_LONG_RANDOM_TOKEN_HERE', TOKEN).replace('PUT_ANOTHER_LONG_RANDOM_KEY_HERE', KEY);

class Range {
  constructor(sheet, row, column, rows = 1, columns = 1) {
    assert(row >= 1 && column >= 1 && rows >= 1 && columns >= 1, 'an empty range');
    assert(row + rows - 1 <= sheet.rows.length && column + columns - 1 <= sheet.columns, `outside ${sheet.name}: ${[row, column, rows, columns]}`);
    Object.assign(this, { sheet, row, column, rows, columns });
    const chain = () => this;
    for (const name of ['setBackground', 'setBackgrounds', 'setFontColor', 'setFontColors', 'setFontWeight', 'setFontSize', 'setVerticalAlignment',
      'setHorizontalAlignment', 'setHorizontalAlignments', 'setWrap', 'setBorder', 'setNumberFormat', 'setNumberFormats', 'createFilter']) {
      this[name] = (...values) => {
        if (name.endsWith('s') && Array.isArray(values[0])) this.check(values[0]);
        return chain();
      };
    }
  }
  check(values) {
    assert.strictEqual(values.length, this.rows);
    values.forEach((line) => assert.strictEqual(line.length, this.columns));
  }
  cells() { return this.sheet.rows.slice(this.row - 1, this.row - 1 + this.rows).map((line) => line.slice(this.column - 1, this.column - 1 + this.columns)); }
  getValues() { return this.cells().map((line) => line.map((cell) => (typeof cell === 'string' && cell[0] === "'" ? cell.slice(1) : cell))); }
  getDisplayValues() {      // a number is a duration here
    const show = (cell) => { const s = Math.round(cell * 86400); return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map((part, index) => (index ? String(part).padStart(2, '0') : part)).join(':'); };
    return this.cells().map((line) => line.map((cell) => (typeof cell === 'number' ? show(cell) : String(cell))));
  }
  getValue() { return this.getValues()[0][0]; }
  setValue(value) { return this.setValues([[value]]); }
  setValues(values) {
    this.check(values);
    values.forEach((line, y) => line.forEach((cell, x) => {
      assert(cell !== undefined && cell !== null, 'an undefined value');
      this.sheet.rows[this.row - 1 + y][this.column - 1 + x] = cell;
    }));
    return this;
  }
  clearContent() { return this.setValues(Array.from({ length: this.rows }, () => Array(this.columns).fill(''))); }
}

class Sheet {
  constructor(name, values = [], columns = 26) {
    this.name = name;
    this.columns = Math.max(columns, ...values.map((line) => line.length));
    this.hidden = false;
    this.rows = Array.from({ length: Math.max(values.length, 100) }, (_, y) => Array.from({ length: this.columns }, (_2, x) => (values[y] || [])[x] ?? ''));
    for (const name2 of ['setRowHeight', 'setColumnWidth', 'setFrozenRows', 'hideColumns', 'setHiddenGridlines', 'setConditionalFormatRules']) this[name2] = () => this;
  }
  getName() { return this.name; }
  setName(name) { this.name = name; return this; }
  hideSheet() { this.hidden = true; return this; }
  getMaxRows() { return this.rows.length; }
  getMaxColumns() { return this.columns; }
  getLastRow() { return this.rows.reduce((last, line, index) => (line.some((cell) => cell !== '') ? index + 1 : last), 0); }
  getRange(...place) { return new Range(this, ...place); }
  blank() { return Array(this.columns).fill(''); }
  insertRowsAfter(row, count) { this.rows.splice(row, 0, ...Array.from({ length: count }, () => this.blank())); }
  insertRowAfter(row) { this.insertRowsAfter(row, 1); }
  insertRowBefore(row) { this.insertRowsAfter(row - 1, 1); }
  deleteRows(row, count) { this.rows.splice(row - 1, count); }
  insertColumnsAfter(column, count) { this.columns += count; this.rows.forEach((line) => line.splice(column, 0, ...Array(count).fill(''))); }
  deleteColumns(column, count) { this.columns -= count; this.rows.forEach((line) => line.splice(column - 1, count)); }
  content(top = 2) { return this.rows.slice(top - 1).filter((line) => line.some((cell) => cell !== '')); }
}

function open(sheets = []) {
  const workbook = {
    sheets,
    getSheetByName: (name) => sheets.find((sheet) => sheet.name === name) || null,
    insertSheet: (name, index = sheets.length) => { const sheet = new Sheet(name); assert(!workbook.getSheetByName(name)); sheets.splice(index, 0, sheet); return sheet; },
    deleteSheet: (sheet) => sheets.splice(sheets.indexOf(sheet), 1),
    getSpreadsheetTimeZone: () => 'UTC'
  };
  const rule = new Proxy({}, { get: (_, name) => () => (name === 'build' ? {} : rule) });
  const services = {
    SpreadsheetApp: { openById: () => workbook, BorderStyle: { SOLID: 1 }, newConditionalFormatRule: () => rule },
    LockService: { getScriptLock: () => ({ waitLock() {}, hasLock: () => true, releaseLock() {} }) },
    ContentService: { MimeType: { JSON: 1 }, createTextOutput: (text) => ({ setMimeType: () => JSON.parse(text) }) },
    Utilities: {
      DigestAlgorithm: { SHA_256: 1 }, Charset: { UTF_8: 1 },
      computeDigest: (_, text) => [...crypto.createHash('sha256').update(text).digest()].map((byte) => (byte > 127 ? byte - 256 : byte)),
      formatDate: (date) => date.toISOString()
    }
  };
  const script = new Function(...Object.keys(services), `${source}\nreturn { doPost, repairTrackingWorkbook, latestFile_, duration_, oldVersion_, text_, action_ };`)(...Object.values(services));
  workbook.script = script;
  workbook.post = (payload) => script.doPost({ postData: { contents: JSON.stringify(payload) } });
  workbook.send = (event, time, more = {}) => workbook.post({ token: TOKEN, product: 'Oudex', device_id: 'a1', machine_name: 'PC-1', app_version: '4.6.0', event, event_time_utc: new Date(time).toISOString(), ...more });
  workbook.devices = () => workbook.getSheetByName('Appareils').content(7);
  return workbook;
}

const HOUR = 3600000, DAY = 24 * HOUR;
const now = Math.floor(Date.now() / 1000) * 1000;
const old = (time) => { const text = new Date(time).toISOString(); return [`${text.slice(8, 10)}/${text.slice(5, 7)}/${text.slice(0, 4)}`, text.slice(11, 19)]; };

const tests = {
  'a late closing is placed at its time and does not hide the opening'() {
    const book = open();
    book.send('app_opened', now - 3 * HOUR);
    book.send('app_opened', now - HOUR);
    assert.deepStrictEqual(book.send('app_closed', now - 2 * HOUR, { session_duration_sec: 3600 }), { ok: true, sheet: 'Historique', duplicate: false });
    assert.deepStrictEqual(book.getSheetByName('Historique').content().map((line) => line[2]),
      ['Ouverture du programme', 'Fermeture du programme', 'Ouverture du programme']);
    const [line] = book.devices();
    assert.strictEqual(line[5].getTime(), now - HOUR);
    assert.deepStrictEqual([line[4], line[7], line[8], line[9]], ['À jour', 'Ouverture du programme', 2, 1 / 24]);
  },
  'an event sent twice is written once'() {
    const book = open();
    book.send('app_opened', now, { event_id: 'x' });
    assert.strictEqual(book.send('app_opened', now, { event_id: 'x' }).duplicate, true);
    assert.strictEqual(book.send('app_opened', now, { event_id: 'other' }).duplicate, true);
    assert.strictEqual(book.getSheetByName('Historique').content().length, 1);
  },
  'a heartbeat is not a line of the history'() {
    const book = open();
    const flow = { product: 'Oudex Flow', device_id: 'f1', app_version: '4.4.5' };
    book.send('app_opened', now - 5 * DAY, flow);
    book.send('heartbeat', now, flow);
    assert.strictEqual(book.getSheetByName('Oudex Flow').content().length, 1);
    assert.strictEqual(book.devices()[0][5].getTime(), now);
    book.send('app_opened', now - HOUR);      // another device: the heartbeat is not forgotten
    assert.strictEqual(book.devices().find((line) => line[13] === 'f1')[5].getTime(), now);
  },
  'the remark is kept, a new installation replaces the previous one, an old version is told'() {
    const book = open();
    book.send('app_opened', now - 40 * DAY, { app_version: '4.4.2' });
    book.getSheetByName('Appareils').rows[6][12] = 'Bureau';
    book.send('app_opened', now - DAY, { device_id: 'a2' });
    book.send('app_opened', now, { device_id: 'b1', machine_name: 'PC-2', app_version: '4.5.10' });
    const lines = Object.fromEntries(book.devices().map((line) => [line[13], line]));
    assert.deepStrictEqual([lines.a1[0], lines.a1[12]], ['Remplacé', 'Bureau']);
    assert.strictEqual(lines.a2[4], 'À jour');
    assert.strictEqual(lines.b1[4], '4.6.0 disponible');
    assert.strictEqual(book.devices()[2][13], 'a1', 'the replaced one is last');
    assert.match(lines.a2[0], /^=INT\(NOW\(\)-F\d+\)$/);
  },
  'an old workbook is converted by the first event and nothing is lost'() {
    const files = ['DB - 28.06.2026 - 22H12.tmpack', 'DB Only - 05.08.2026 - 13H42.tmpack', ''];
    const head = ['ID appareil', 'Appareil', 'Date', 'Heure', 'Action', 'Version'];
    const history = [head, ['a1', 'PC-1', ...old(now - 2 * DAY), 'Fermeture du programme', '4.4.2', ...files, '1h 02m 03s', 'e1'],
      ['a1', 'PC-1', ...old(now - DAY), 'Ouverture du programme', '4.4.2', ...files, '', 'e2'],
      ['a1', 'PC-1', ...old(now - 3 * DAY), 'Mise a jour base + pieces reussie', '4.4.2', ...files, '', 'e3'],
      ['manual-test-device', 'x', ...old(now), 'Ouverture', '1', '', '', '', '', 'e4']];
    const flow = [head, ['f1', 'PC-9', ...old(now - HOUR), 'Heartbeat', '4.4.5', 'Base 02.09.2026.db', 'x.db', '', 'e5'],
      ['f1', 'PC-9', ...old(now - 9 * DAY), 'Ouverture du programme', '4.4.5', 'Base 02.09.2026.db', 'x.db', '', 'e6']];
    const book = open([new Sheet('Historique', history, 11), new Sheet('Oudex Flow', flow, 10), new Sheet('Suivi appareils'), new Sheet('Appareils', [head])]);
    assert.strictEqual(book.send('app_opened', now).ok, true);
    assert.deepStrictEqual(book.sheets.filter((sheet) => !sheet.hidden).map((sheet) => sheet.name).sort(), ['Appareils', 'Historique', 'Oudex Flow']);
    assert.strictEqual(book.getSheetByName('Archive Historique').content().length, 4);
    const lines = book.getSheetByName('Historique').content();
    assert.deepStrictEqual(lines.map((line) => line[7]).slice(1), ['e2', 'e1', 'e3']);
    assert.strictEqual(lines[2][4], 'DB Only - 05.08.2026 - 13H42');
    assert.strictEqual(Math.round(lines[2][5] * 86400), 3723);
    assert.strictEqual(lines[3][2], 'Mise à jour base + pièces réussie');
    assert.strictEqual(book.getSheetByName('Oudex Flow').content().length, 1);
    assert.strictEqual(book.devices().find((line) => line[13] === 'f1')[5].getTime(), now - HOUR);
    const count = book.sheets.length;
    book.script.repairTrackingWorkbook();
    assert.strictEqual(book.sheets.length, count);
  },
  'a conversion that was interrupted is finished'() {
    const book = open();
    book.send('app_opened', now - HOUR);
    book.getSheetByName('Historique').setName('En cours Historique');
    book.send('app_opened', now);
    assert.strictEqual(book.getSheetByName('Historique').content().length, 2);
  },
  'the tokens are checked, and only the read key reads'() {
    const book = open();
    book.send('app_opened', now - HOUR);
    assert.strictEqual(book.post({ token: 'wrong' }).error, 'invalid_token');
    for (const key of ['', TOKEN, null]) assert.deepStrictEqual(book.post({ read_key: key }), { ok: false, error: 'invalid_key' });
    const answer = book.post({ read_key: KEY });
    assert.deepStrictEqual([answer.ok, answer.devices.length, answer.events.length], [true, 1, 1]);
    assert.deepStrictEqual([answer.devices[0].seen, answer.devices[0].current, answer.events[0].time], [now - HOUR, true, now - HOUR]);
  },
  'a test writes nothing, and what a device sends is never a formula'() {
    const book = open();
    assert.strictEqual(book.send('telemetry_new_script_test', now).test, true);
    assert.strictEqual(book.sheets.length, 0);
    book.send('app_opened', now, { machine_name: '=HYPERLINK("x")' });
    assert.strictEqual(book.getSheetByName('Historique').content()[0][1][0], "'");
    book.send('app_opened', now + 1000, { device_id: 'b1' });
    for (const line of book.devices()) assert.notStrictEqual(line[1][0], '=', 'read again from the history');
  },
  'names, durations and old versions'() {
    const { script } = open();
    assert.strictEqual(script.latestFile_(['DB - 24.07.2026 - 12H56.tmpack', 'DB Only - 05.08.2026 - 13H42.tmpack', '']), 'DB Only - 05.08.2026 - 13H42');
    assert.strictEqual(Math.round(script.duration_('4m 10s') * 86400), 250);
    assert.strictEqual(script.duration_(''), '');
    assert.deepStrictEqual(['4.4.2002', '4.6.0', '4.5.10'].map(script.oldVersion_), ['4.4.2', '4.6.0', '4.5.10']);
    assert.strictEqual(script.action_('Mise à jour programme lancée'), 'Mise à jour programme lancée');
  }
};

let failed = 0;
for (const [name, test] of Object.entries(tests)) {
  try { test(); console.log('ok   ' + name); } catch (error) { failed++; console.log('FAIL ' + name + '\n' + error.stack); }
}
process.exit(failed ? 1 : 0);
