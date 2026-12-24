// Receives the events of Oudex and Oudex Flow, and keeps the tracking workbook.
//
//   Appareils    one line per installation: is it used, is it up to date, how much is it used
//   Historique   the events of Oudex, the latest first
//   Oudex Flow   the events of Oudex Flow, the latest first
//
// Principles
// - An event has its place by the time it happened, not by the time it arrived: Oudex reports its closing at its
//   next start only.
// - "Appareils" is calculated from the histories after each event, so it repairs itself. Only the column "Remarque"
//   is written by hand, and it is kept.
// - A heartbeat says that a device is alive. It updates "Appareils" and is not a line of the history.
// - Dates and durations are real values, in the time zone of the workbook: they can be sorted and filtered.
//
// A workbook of the previous version is converted by the first event received. Its sheets stay, hidden: "Archive …".

// The token is also in manifest.json (telemetry.token). The identifier is in the address of the spreadsheet.
const TELEMETRY_TOKEN = 'PUT_A_LONG_RANDOM_TOKEN_HERE';
const SPREADSHEET_ID = 'PUT_SPREADSHEET_ID_HERE';
// Lets an application of the owner read the tracking. Never the token above: every installed program knows that one.
const READ_KEY = 'PUT_ANOTHER_LONG_RANDOM_KEY_HERE';
const READ_EVENTS = 300;

const DEVICES_SHEET = 'Appareils';
const HISTORY_SHEETS = { 'Oudex': 'Historique', 'Oudex Flow': 'Oudex Flow' };
const OLD_TRACKING_SHEET = 'Suivi appareils';
const ARCHIVE_PREFIX = 'Archive ';
const DRAFT_PREFIX = 'En cours ';

const ACTIVE_DAYS = 7;        // used during the last days: active
const WATCH_DAYS = 30;        // then to watch, then inactive
const USAGE_DAYS = 30;        // openings and time of use are counted on this period
const DAY = 86400000;

const HISTORY_HEADERS = ['Date et heure', 'Appareil', 'Action', 'Version', 'Base de données', 'Durée session', 'ID appareil', 'ID evenement'];
const HISTORY_WIDTHS = [150, 150, 270, 75, 300, 105, 260, 120];
const HISTORY_FORMATS = ['dd/mm/yyyy hh:mm:ss', '@', '@', '@', '@', '[h]:mm:ss', '@', '@'];
const HISTORY_ALIGN = ['center', 'left', 'left', 'center', 'left', 'center', 'left', 'left'];

const DEVICE_HEADERS = ['État', 'Appareil', 'Produit', 'Version', 'Mise à jour', 'Dernière activité', 'Absence', 'Dernière action',
  'Ouvertures 30 j', 'Utilisation 30 j', 'Base de données', 'Suivi depuis', 'Remarque', 'ID appareil'];
const DEVICE_WIDTHS = [105, 150, 95, 75, 150, 135, 90, 230, 115, 115, 300, 105, 220, 260];
const DEVICE_FORMATS = ['[<=' + ACTIVE_DAYS + ']"Actif";[<=' + WATCH_DAYS + ']"À surveiller";"Inactif"', '@', '@', '@', '@', 'dd/mm/yyyy hh:mm',
  '[=0]"aujourd’hui";0" j"', '@', '0', '[h]"h "mm', '@', 'dd/mm/yyyy', '@', '@'];
const DEVICE_ALIGN = ['center', 'left', 'left', 'center', 'center', 'center', 'center', 'left', 'center', 'center', 'left', 'center', 'left', 'left'];
const DEVICE_TOP = 6;         // title, subtitle, two lines of key figures, one empty line, headings
const REPLACED = 'Remplacé';

// The colours of the program (app/report_palette.py).
const NIGHT = '#111c32', HEADER = '#172338', SKY = '#38bdf8', GOLD = '#ffd336', MUTED = '#a7b4c8', INK = '#172338', GREY = '#6b7a99', LINE = '#dde6f5';
const GREEN = '#047857', GREEN_BACK = '#d9f7eb', AMBER = '#9a5b00', AMBER_BACK = '#fff3c9', RED = '#c62828', RED_BACK = '#fde3e3';
const DEVICE_COLORS = ['#e8f5e9', '#e3f2fd', '#fff8e1', '#f3e5f5', '#e0f2f1', '#fce4ec', '#ede7f6', '#f1f8e9'];

const OPENED = 'Ouverture du programme';
const CLOSED = 'Fermeture du programme';
const HEARTBEAT = 'Heartbeat';
const TEST = 'Test télémétrie';
const DB_ONLY = 'Mise à jour base sans pièces réussie';
const DB_FULL = 'Mise à jour base + pièces réussie';
const DB_RECENT = 'Mise à jour base + pièces 7 jours réussie';
const PROGRAM = 'Mise à jour programme lancée';
// Every way the programs have named an action, without accents and in small letters.
const ACTIONS = {
  'app_opened': OPENED, 'ouverture': OPENED, 'ouverture du programme': OPENED,
  'app_closed': CLOSED, 'fermeture': CLOSED, 'fermeture du programme': CLOSED,
  'heartbeat': HEARTBEAT,
  'update_available': 'Mise à jour disponible', 'mise a jour disponible': 'Mise à jour disponible',
  'program_update_started': PROGRAM, 'program_installer_started': PROGRAM, 'mise a jour programme lancee': PROGRAM,
  'lancement de la mise a jour du programme': PROGRAM,
  'database_update_applied': DB_ONLY, 'data_update_applied': DB_ONLY, 'mise a jour base appliquee': DB_ONLY, 'mise a jour base reussie': DB_ONLY,
  'mise a jour base sans pieces reussie': DB_ONLY,
  'database_update_full_applied': DB_FULL, 'mise a jour base + pieces reussie': DB_FULL,
  'database_update_recent_applied': DB_RECENT, 'mise a jour base + pieces 7 jours reussie': DB_RECENT,
  'telemetry_enabled_from_ui': 'Activation télémétrie', 'activation telemetrie': 'Activation télémétrie',
  'telemetry_new_script_test': TEST, 'test telemetrie': TEST
};

// ---------------------------------------------------------------------------
// Web application
// ---------------------------------------------------------------------------
function doGet() {
  return json_({ ok: true, service: 'Oudex telemetry' });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(25000);
    const payload = e && e.postData && e.postData.contents ? JSON.parse(e.postData.contents) : {};
    if (payload.read_key !== undefined) {
      return json_(READ_KEY.indexOf('PUT_') !== 0 && payload.read_key === READ_KEY ? tracking_() : { ok: false, error: 'invalid_key' });
    }
    if (String(payload.token || '') !== TELEMETRY_TOKEN) {
      return json_({ ok: false, error: 'invalid_token' });
    }
    const event = eventFromPayload_(payload);
    if (event.action === TEST) {
      return json_({ ok: true, test: true });
    }
    const workbook = SpreadsheetApp.openById(SPREADSHEET_ID);
    convertOldWorkbook_(workbook);
    const inserted = event.action === HEARTBEAT || insertEvent_(historySheet_(workbook, event.product), event);
    if (inserted) {
      refreshDevices_(workbook, [event]);
    }
    return json_({ ok: true, sheet: HISTORY_SHEETS[event.product], duplicate: !inserted });
  } catch (err) {
    return json_({ ok: false, error: String(err && err.message ? err.message : err) });
  } finally {
    if (lock.hasLock()) {
      lock.releaseLock();
    }
  }
}

// What the workbook shows, for an application: dates in milliseconds, durations in seconds.
function tracking_() {
  const workbook = SpreadsheetApp.openById(SPREADSHEET_ID);
  const now = new Date();
  const events = allEvents_(workbook);
  const devices = deviceList_(events, readDevices_(workbook.getSheetByName(DEVICES_SHEET)), [], now);
  return {
    ok: true,
    now: now.getTime(),
    devices: devices.map(function(line) {
      return { id: line.deviceId, name: line.device, product: line.product, version: line.version, latest: line.latest, current: line.current,
        replaced: line.replaced, seen: line.time.getTime(), since: line.since.getTime(), action: line.action, openings: line.openings,
        usage: Math.round(line.usage * 86400), base: line.base, note: line.note };
    }),
    events: events.sort(function(left, right) { return right.time - left.time; }).slice(0, READ_EVENTS).map(function(event) {
      return { time: event.time.getTime(), id: event.deviceId, name: event.device, product: event.product, action: event.action,
        version: event.version, base: event.base, duration: Math.round(event.duration * 86400) };
    })
  };
}

// To run by hand from the editor: converts an old workbook at once, calculates "Appareils" again.
function repairTrackingWorkbook() {
  const lock = LockService.getScriptLock();
  lock.waitLock(25000);
  try {
    const workbook = SpreadsheetApp.openById(SPREADSHEET_ID);
    convertOldWorkbook_(workbook);
    Object.keys(HISTORY_SHEETS).forEach(function(product) { historySheet_(workbook, product); });
    refreshDevices_(workbook, []);
  } finally {
    lock.releaseLock();
  }
}

// ---------------------------------------------------------------------------
// Events
// ---------------------------------------------------------------------------
function eventFromPayload_(payload) {
  const files = [payload['Fichier DB'], payload['Fichier DB Complet'] || payload.data_full_filename,
    payload['Fichier DB - only'] || payload.data_db_only_filename, payload['Fichier DB - 7 jours'] || payload.data_recent_filename];
  const product = isOudexFlow_(payload) ? 'Oudex Flow' : 'Oudex';
  const event = {
    product: product,
    time: eventTime_(payload),
    device: text_(payload.Appareil || payload.machine_name || payload.device_id),
    action: payloadAction_(payload),
    version: text_(payload.Version || payload.app_version || payload.app_version_installed || payload.version),
    base: latestFile_(files) || (product === 'Oudex Flow' ? text_(payload.db_file_name) : ''),
    duration: Number(payload.session_duration_sec) > 0 ? Number(payload.session_duration_sec) / 86400
      : duration_(payload['Duree session'] || payload['Durée session'] || payload.session_duration_text),
    deviceId: text_(payload['ID appareil'] || payload.device_id || payload['Device ID'])
  };
  event.id = text_(payload.event_id) || eventId_(event);
  return event;
}

function isOudexFlow_(payload) {
  const names = [payload.product, payload.db_file_name, payload['Base locale']].join(' ').toLowerCase();
  return /oudex flow|dossierflow|suivipro/.test(names);
}

function eventTime_(payload) {
  const candidates = [payload.event_time_utc, payload.timestamp_utc, payload['Timestamp UTC']];
  for (const item of candidates) {
    const parsed = new Date(item || '');
    if (!isNaN(parsed.getTime())) {
      return parsed;
    }
  }
  return oldTime_(payload.Date, payload.Heure) || new Date();
}

function payloadAction_(payload) {
  if (payload.event === 'data_update_applied') {
    return { data_full: DB_FULL, data_recent_attachments: DB_RECENT }[payload.update_scope] || DB_ONLY;
  }
  return action_(payload.Action || payload.event);
}

function action_(input) {
  const raw = String(input || '').trim();
  const key = raw.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  return ACTIONS[key] || text_(raw) || 'Action';
}

// The pack received last, by the date in its name: "DB Only - 05.08.2026 - 13H42.tmpack".
function latestFile_(names) {
  let best = '', bestStamp = '';
  names.forEach(function(name) {
    const found = String(name || '').match(/(\d{2})\.(\d{2})\.(\d{4})(?:\D+(\d{1,2})H(\d{2}))?/i);
    const stamp = found ? found[3] + found[2] + found[1] + pad2_(found[4]) + pad2_(found[5]) : '0';
    if (name && stamp > bestStamp) {
      best = name;
      bestStamp = stamp;
    }
  });
  return text_(best).replace(/\.tmpack$/i, '');
}

// "1h 31m 23s" in days, the unit of a duration in a spreadsheet.
function duration_(input) {
  const found = String(input || '').match(/^(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?$/);
  const seconds = found ? Number(found[1] || 0) * 3600 + Number(found[2] || 0) * 60 + Number(found[3] || 0) : 0;
  return seconds ? seconds / 86400 : '';
}

function eventId_(event) {
  const seed = [event.product, event.deviceId, event.time.toISOString(), event.action, event.version].join('|');
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, seed, Utilities.Charset.UTF_8);
  return 'server-' + digest.map(function(byte) { return ('0' + ((byte + 256) % 256).toString(16)).slice(-2); }).join('').slice(0, 32);
}

// ---------------------------------------------------------------------------
// Histories
// ---------------------------------------------------------------------------
function historySheet_(workbook, product) {
  const name = HISTORY_SHEETS[product];
  let sheet = workbook.getSheetByName(name);
  if (!sheet) {
    sheet = workbook.insertSheet(name);
    writeHistory_(sheet, []);
  }
  return sheet;
}

function eventRow_(event) {
  return [event.time, event.device, event.action, event.version, event.base, event.duration, event.deviceId, event.id];
}

function insertEvent_(sheet, event) {
  const count = Math.max(0, sheet.getLastRow() - 1);
  const known = count ? sheet.getRange(2, 1, count, HISTORY_HEADERS.length).getValues() : [];
  const sameTime = event.time.getTime();
  const duplicate = known.some(function(row) {
    return row[7] === event.id || (row[6] === event.deviceId && row[2] === event.action && time_(row[0]) === sameTime);
  });
  if (duplicate) {
    return false;
  }
  let position = known.findIndex(function(row) { return time_(row[0]) <= sameTime; });
  position = (position < 0 ? known.length : position) + 2;
  if (position > sheet.getMaxRows()) {
    sheet.insertRowAfter(sheet.getMaxRows());
  } else {
    sheet.insertRowBefore(position);
  }
  writeEvents_(sheet, position, [event]);
  return true;
}

function writeEvents_(sheet, top, events) {
  const columns = HISTORY_HEADERS.length;
  const range = sheet.getRange(top, 1, events.length, columns);
  // The formats first: a version such as 4.4.2 would become a date.
  range.setNumberFormats(events.map(function() { return HISTORY_FORMATS; }));
  range.setValues(events.map(eventRow_));
  range.setHorizontalAlignments(events.map(function() { return HISTORY_ALIGN; }));
  range.setBackgrounds(events.map(function(event) {
    return HISTORY_HEADERS.map(function(_, index) { return index === 1 ? deviceColor_(event.deviceId) : '#ffffff'; });
  }));
  range.setFontColors(events.map(function(event) {
    return HISTORY_HEADERS.map(function(_, index) { return index === 2 ? actionColor_(event.action) : index > 5 ? GREY : INK; });
  }));
  range.setFontWeight('normal').setVerticalAlignment('middle').setWrap(false)
    .setBorder(null, null, true, null, null, true, LINE, SpreadsheetApp.BorderStyle.SOLID);
}

function writeHistory_(sheet, events) {
  const columns = HISTORY_HEADERS.length;
  resize_(sheet, Math.max(events.length + 1, 2), columns);
  heading_(sheet, 1, HISTORY_HEADERS, HISTORY_WIDTHS);
  sheet.setFrozenRows(1);
  if (events.length) {
    writeEvents_(sheet, 2, events);
  }
  sheet.getRange(1, 1, sheet.getMaxRows(), columns).createFilter();
  sheet.hideColumns(columns);
  sheet.setHiddenGridlines(true);
}

function readHistory_(sheet, product) {
  const count = sheet ? sheet.getLastRow() - 1 : 0;
  if (count < 1) {
    return [];
  }
  // As a value, a duration would be a date that depends on the time zones: its text is safe.
  const durations = sheet.getRange(2, 6, count, 1).getDisplayValues();
  return sheet.getRange(2, 1, count, HISTORY_HEADERS.length).getValues().map(function(row, index) {
    row[5] = durations[index][0];
    return row;
  }).filter(function(row) { return time_(row[0]); }).map(function(row) {
    return { product: product, time: new Date(time_(row[0])), device: String(row[1]), action: String(row[2]), version: String(row[3]),
      base: String(row[4]), duration: days_(row[5]), deviceId: String(row[6]), id: String(row[7]) };
  });
}

function actionColor_(action) {
  return action === OPENED ? GREEN : action === CLOSED ? GREY : action.indexOf('Mise à jour') === 0 ? AMBER : INK;
}

function deviceColor_(deviceId) {
  let hash = 0;
  for (const letter of String(deviceId)) {
    hash = ((hash * 31) + letter.charCodeAt(0)) >>> 0;
  }
  return DEVICE_COLORS[hash % DEVICE_COLORS.length];
}

// ---------------------------------------------------------------------------
// Devices
// ---------------------------------------------------------------------------
function refreshDevices_(workbook, signals) {
  let sheet = workbook.getSheetByName(DEVICES_SHEET);
  const known = readDevices_(sheet);
  const devices = deviceList_(allEvents_(workbook), known, signals, new Date());
  if (!sheet) {
    sheet = workbook.insertSheet(DEVICES_SHEET, 0);
  }
  writeDevices_(sheet, devices, workbook.getSpreadsheetTimeZone());
}

function allEvents_(workbook) {
  return Object.keys(HISTORY_SHEETS).reduce(function(events, product) {
    return events.concat(readHistory_(workbook.getSheetByName(HISTORY_SHEETS[product]), product));
  }, []);
}

function readDevices_(sheet) {
  const count = sheet ? sheet.getLastRow() - DEVICE_TOP : 0;
  if (count < 1) {
    return [];
  }
  return sheet.getRange(DEVICE_TOP + 1, 1, count, DEVICE_HEADERS.length).getValues().filter(function(row) { return row[13]; }).map(function(row) {
    return { device: String(row[1]), product: String(row[2]), version: String(row[3]), time: new Date(time_(row[5])), action: String(row[7]),
      base: String(row[10]), since: new Date(time_(row[11]) || time_(row[5])), note: String(row[12]), deviceId: String(row[13]) };
  });
}

// One line per installation. "known" are the lines of the sheet: they keep the remark and the last heartbeat.
function deviceList_(events, known, signals, now) {
  const devices = {};
  function device(item) {
    const key = item.product + '|' + item.deviceId;
    devices[key] = devices[key] || { product: item.product, deviceId: item.deviceId, time: new Date(0), since: item.since || item.time,
      action: '', actionTime: 0, version: '', device: '', base: '', note: '', openings: 0, usage: 0 };
    return devices[key];
  }
  function seen(item) {
    const line = device(item);
    if (item.time >= line.time) {
      line.time = item.time;
      line.version = item.version || line.version;
      line.device = item.device || line.device;
      line.base = item.base || line.base;
    }
    const since = item.since || item.time;
    line.since = since < line.since ? since : line.since;
    return line;
  }
  events.filter(function(event) { return event.deviceId; }).forEach(function(event) {
    const line = seen(event);
    if (event.time.getTime() >= line.actionTime) {
      line.actionTime = event.time.getTime();
      line.action = event.action;
    }
    if (now - event.time <= USAGE_DAYS * DAY) {
      line.openings += event.action === OPENED ? 1 : 0;
      line.usage += event.action === CLOSED ? Number(event.duration) || 0 : 0;
    }
  });
  known.forEach(function(item) {
    const line = seen(item);
    line.note = item.note;
    line.action = line.action || item.action;
  });
  signals.filter(function(event) { return event.deviceId; }).forEach(seen);

  const list = Object.keys(devices).map(function(key) { return devices[key]; });
  const latest = {};
  list.forEach(function(line) {
    if (!latest[line.product] || compareVersions_(line.version, latest[line.product]) > 0) {
      latest[line.product] = line.version;
    }
  });
  list.forEach(function(line) {
    // A new installation on the same computer has a new identifier: the previous one is not a lost device.
    line.replaced = list.some(function(other) {
      return other !== line && other.product === line.product && other.device === line.device && other.time > line.time;
    });
    line.latest = latest[line.product];
    line.current = compareVersions_(line.version, line.latest) >= 0;
    line.days = Math.floor((now - line.time) / DAY);
  });
  return list.sort(function(left, right) { return left.replaced - right.replaced || right.time - left.time; });
}

function writeDevices_(sheet, devices, zone) {
  const columns = DEVICE_HEADERS.length;
  const top = DEVICE_TOP + 1;
  const inUse = devices.filter(function(line) { return !line.replaced; });
  const active = inUse.filter(function(line) { return line.days <= ACTIVE_DAYS; });
  if (sheet.getRange(DEVICE_TOP, 1).getValue() !== DEVICE_HEADERS[0]) {
    resize_(sheet, Math.max(devices.length, 1) + DEVICE_TOP, columns);
    layoutDevices_(sheet);
  }
  const missing = devices.length + DEVICE_TOP - sheet.getMaxRows();
  if (missing > 0) {
    sheet.insertRowsAfter(sheet.getMaxRows(), missing);
  }
  sheet.getRange(2, 1).setValue('Une ligne par installation. Calculé le ' + Utilities.formatDate(new Date(), zone, 'dd/MM/yyyy à HH:mm')
    + '. La colonne « Remarque » est à vous : elle est conservée.');
  const outdated = active.filter(function(line) { return !line.current; }).length;
  const versions = Object.keys(HISTORY_SHEETS).map(function(product) {
    const line = devices.find(function(item) { return item.product === product; });
    return line ? line.latest : '-';
  });
  sheet.getRange(3, 1, 2, 8).setNumberFormat('@').setValues([
    ['ACTIFS', 'À SURVEILLER OU INACTIFS', '', 'ACTIFS À METTRE À JOUR', '', 'DERNIÈRE VERSION OUDEX', '', 'DERNIÈRE VERSION OUDEX FLOW'],
    [String(active.length), String(inUse.length - active.length), '', String(outdated), '', versions[0], '', versions[1]]
  ]);
  sheet.getRange(top, 1, sheet.getMaxRows() - DEVICE_TOP, columns).clearContent();
  if (!devices.length) {
    return;
  }

  const range = sheet.getRange(top, 1, devices.length, columns);
  range.setNumberFormats(devices.map(function(line) {
    return DEVICE_FORMATS.map(function(format, index) { return index === 0 && line.replaced ? '@' : format; });
  }));
  range.setValues(devices.map(function(line, index) {
    // The age is a formula, so the state stays right on the days without any event.
    const age = '=INT(NOW()-F' + (top + index) + ')';
    return [line.replaced ? REPLACED : age, text_(line.device), line.product, text_(line.version),
      line.replaced ? '-' : line.current ? 'À jour' : line.latest + ' disponible', line.time, age, text_(line.action) || 'Présence',
      line.openings, line.usage || '', text_(line.base), line.since, text_(line.note), text_(line.deviceId)];
  }));
  range.setHorizontalAlignments(devices.map(function() { return DEVICE_ALIGN; }));
  range.setFontColors(devices.map(function(line) {
    return DEVICE_HEADERS.map(function(_, index) {
      return line.replaced || index === 13 ? GREY : index === 4 ? (line.current ? GREEN : AMBER) : INK;
    });
  }));
  range.setFontWeight('normal').setVerticalAlignment('middle').setWrap(false).setBackground('#ffffff')
    .setBorder(null, null, true, null, null, true, LINE, SpreadsheetApp.BorderStyle.SOLID);
  sheet.getRange(top, 1, devices.length, 2).setFontWeight('bold');

  const states = sheet.getRange(top, 1, devices.length, 1);
  function rule() { return SpreadsheetApp.newConditionalFormatRule().setRanges([states]); }
  sheet.setConditionalFormatRules([
    rule().whenTextEqualTo(REPLACED).setFontColor(GREY).build(),
    rule().whenNumberLessThanOrEqualTo(ACTIVE_DAYS).setBackground(GREEN_BACK).setFontColor(GREEN).build(),
    rule().whenNumberLessThanOrEqualTo(WATCH_DAYS).setBackground(AMBER_BACK).setFontColor(AMBER).build(),
    rule().whenNumberGreaterThan(WATCH_DAYS).setBackground(RED_BACK).setFontColor(RED).build()
  ]);
}

function layoutDevices_(sheet) {
  const columns = DEVICE_HEADERS.length;
  sheet.getRange(1, 1, DEVICE_TOP - 1, columns).setBackground(NIGHT).setVerticalAlignment('middle').setWrap(false);
  sheet.getRange(1, 1).setValue('Suivi des appareils').setFontColor('#ffffff').setFontSize(16).setFontWeight('bold');
  sheet.getRange(2, 1).setFontColor(MUTED);
  sheet.getRange(3, 1, 1, columns).setFontColor(MUTED).setFontSize(8).setHorizontalAlignment('left');
  sheet.getRange(4, 1, 1, columns).setFontColor(GOLD).setFontSize(16).setFontWeight('bold').setHorizontalAlignment('left');
  [34, 22, 20, 30, 8].forEach(function(height, index) { sheet.setRowHeight(index + 1, height); });
  heading_(sheet, DEVICE_TOP, DEVICE_HEADERS, DEVICE_WIDTHS);
  sheet.setFrozenRows(DEVICE_TOP);
  sheet.setHiddenGridlines(true);
}

// ---------------------------------------------------------------------------
// The workbook of the previous version
// ---------------------------------------------------------------------------
function convertOldWorkbook_(workbook) {
  let signals = [];
  let converted = false;
  Object.keys(HISTORY_SHEETS).forEach(function(product) {
    const name = HISTORY_SHEETS[product];
    const old = workbook.getSheetByName(name);
    let draft = workbook.getSheetByName(DRAFT_PREFIX + name);
    if (!old && draft) {          // stopped between the two names, below: the draft is complete
      draft.setName(name);
      return;
    }
    if (!old || old.getRange(1, 1).getValue() !== 'ID appareil') {
      return;
    }
    if (draft) {
      workbook.deleteSheet(draft);
    }
    const events = oldEvents_(old, product);
    draft = workbook.insertSheet(DRAFT_PREFIX + name);
    writeHistory_(draft, events.filter(function(event) { return event.action !== HEARTBEAT; }));
    archive_(workbook, old);
    draft.setName(name);
    signals = signals.concat(events);
    converted = true;
  });
  const devices = workbook.getSheetByName(DEVICES_SHEET);
  if (devices && devices.getRange(1, 1).getValue() === 'ID appareil') {
    archive_(workbook, devices);
    converted = true;
  }
  if (converted) {
    refreshDevices_(workbook, signals);
    const tracking = workbook.getSheetByName(OLD_TRACKING_SHEET);
    if (tracking) {
      tracking.hideSheet();
    }
  }
}

function archive_(workbook, sheet) {
  let name = ARCHIVE_PREFIX + sheet.getName();
  while (workbook.getSheetByName(name)) {
    name += ' (2)';
  }
  sheet.setName(name).hideSheet();
}

// The rows of an old history, the latest first, each event once.
function oldEvents_(sheet, product) {
  const count = sheet.getLastRow() - 1;
  if (count < 1) {
    return [];
  }
  const flow = product === 'Oudex Flow';
  const seen = {};
  const events = [];
  sheet.getRange(2, 1, count, flow ? 10 : 11).getDisplayValues().forEach(function(row) {
    const time = oldTime_(row[2], row[3]);
    const action = action_(row[4]);
    if (!time || action === TEST || /^(codex-test|manual-test-device)$/.test(row[0])) {
      return;
    }
    const event = { product: product, time: time, device: text_(row[1]), action: action, version: oldVersion_(row[5]),
      base: latestFile_(flow ? [row[6]] : row.slice(6, 9)), duration: duration_(row[flow ? 8 : 9]), deviceId: text_(row[0]) };
    event.id = text_(row[flow ? 9 : 10]) || eventId_(event);
    const key = [event.deviceId, time.getTime(), action].join('|');
    if (!seen[key]) {
      seen[key] = true;
      events.push(event);
    }
  });
  return events.sort(function(left, right) { return right.time - left.time; });
}

// The programs write "Date" and "Heure" in universal time.
function oldTime_(date, hour) {
  const day = String(date || '').match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  const time = String(hour || '').match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/) || [0, 0, 0, 0];
  return day ? new Date(Date.UTC(day[3], day[2] - 1, day[1], time[1], time[2], time[3] || 0)) : null;
}

// Google Sheets had taken some versions for a date, such as 4.4.2002.
function oldVersion_(input) {
  return text_(input).replace(/^(\d+\.\d+)\.20(\d{2})$/, function(_, start, end) { return start + '.' + Number(end); });
}

// ---------------------------------------------------------------------------
// Tools
// ---------------------------------------------------------------------------
function heading_(sheet, row, headers, widths) {
  sheet.getRange(row, 1, 1, headers.length).setNumberFormat('@').setValues([headers])
    .setBackground(HEADER).setFontColor(SKY).setFontWeight('bold').setHorizontalAlignment('center').setVerticalAlignment('middle').setWrap(false);
  sheet.setRowHeight(row, 32);
  widths.forEach(function(width, index) { sheet.setColumnWidth(index + 1, width); });
}

function resize_(sheet, rows, columns) {
  if (sheet.getMaxColumns() < columns) {
    sheet.insertColumnsAfter(sheet.getMaxColumns(), columns - sheet.getMaxColumns());
  } else if (sheet.getMaxColumns() > columns) {
    sheet.deleteColumns(columns + 1, sheet.getMaxColumns() - columns);
  }
  if (sheet.getMaxRows() < rows) {
    sheet.insertRowsAfter(sheet.getMaxRows(), rows - sheet.getMaxRows());
  } else if (sheet.getMaxRows() > rows) {
    sheet.deleteRows(rows + 1, sheet.getMaxRows() - rows);
  }
}

function compareVersions_(left, right) {
  const parts = [left, right].map(function(version) { return String(version || '').split('.').map(function(part) { return parseInt(part, 10) || 0; }); });
  for (let index = 0; index < 4; index++) {
    const difference = (parts[0][index] || 0) - (parts[1][index] || 0);
    if (difference) {
      return difference;
    }
  }
  return 0;
}

function time_(value) {
  return value && typeof value.getTime === 'function' ? value.getTime() : 0;
}

// "1:31:23" in days.
function days_(text) {
  const parts = String(text || '').split(':').map(Number);
  return parts.length === 3 ? (parts[0] * 3600 + parts[1] * 60 + parts[2]) / 86400 || 0 : 0;
}

// What a device sends is text: never a formula.
function text_(input) {
  const text = String(input === null || input === undefined ? '' : input).trim().slice(0, 200);
  return /^[=+\-@]/.test(text) ? "'" + text : text;
}

function pad2_(value) {
  return ('0' + Number(value || 0)).slice(-2);
}

function json_(content) {
  return ContentService.createTextOutput(JSON.stringify(content)).setMimeType(ContentService.MimeType.JSON);
}
