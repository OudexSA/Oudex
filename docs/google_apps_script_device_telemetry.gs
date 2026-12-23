// The token is also in manifest.json (telemetry.token). The identifier is in the address of the spreadsheet.
const TELEMETRY_TOKEN = 'PUT_A_LONG_RANDOM_TOKEN_HERE';
const SPREADSHEET_ID = 'PUT_SPREADSHEET_ID_HERE';

const OUDEX_SHEET_NAME = 'Historique';
const OUDEX_DEVICES_SHEET_NAME = 'Appareils';
const OUDEX_FLOW_SHEET_NAME = 'Oudex Flow';
const LEGACY_SHEET_NAME = 'Suivi appareils';
const TECHNICAL_EVENT_HEADER = 'ID evenement';

const OUDEX_HEADERS = [
  'ID appareil',
  'Appareil',
  'Date',
  'Heure',
  'Action',
  'Version',
  'Fichier DB Complet',
  'Fichier DB - only',
  'Fichier DB - 7 jours',
  'Durée session'
];

const OUDEX_FLOW_HEADERS = [
  'ID appareil',
  'Appareil',
  'Date',
  'Heure',
  'Action',
  'Version',
  'Fichier DB',
  'Base locale',
  'Durée session'
];

const OUDEX_WIDTHS = [190, 135, 95, 85, 230, 75, 235, 235, 270, 105];
const OUDEX_FLOW_WIDTHS = [190, 135, 95, 85, 230, 75, 285, 180, 105];
const DEVICE_COLORS = [
  '#e8f5e9', '#e3f2fd', '#fff8e1', '#f3e5f5',
  '#e0f2f1', '#fce4ec', '#ede7f6', '#f1f8e9'
];

function doGet() {
  return json_({ ok: true, service: 'Oudex telemetry' });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(25000);
    const payload = parsePayload_(e);
    if (String(payload.token || '') !== TELEMETRY_TOKEN) {
      return json_({ ok: false, error: 'invalid_token' });
    }

    const target = routeTarget_(payload);
    const sheet = getSheet_(target.sheetName);
    ensureSheetLayout_(sheet, target.headers, target.widths);
    const eventId = eventId_(payload, target.sheetName, target.row);
    const inserted = insertHistoryRow_(sheet, target.headers, target.row, eventId);

    if (inserted && target.sheetName === OUDEX_SHEET_NAME) {
      updateDeviceSummary_(target.row, eventId);
    }

    return json_({ ok: true, sheet: target.sheetName, duplicate: !inserted });
  } catch (err) {
    return json_({ ok: false, error: String(err && err.message ? err.message : err) });
  } finally {
    if (lock.hasLock()) {
      lock.releaseLock();
    }
  }
}

function parsePayload_(e) {
  if (!e || !e.postData || !e.postData.contents) {
    return {};
  }
  return JSON.parse(e.postData.contents);
}

function routeTarget_(payload) {
  if (isOudexFlow_(payload)) {
    return {
      sheetName: OUDEX_FLOW_SHEET_NAME,
      headers: OUDEX_FLOW_HEADERS,
      widths: OUDEX_FLOW_WIDTHS,
      row: buildOudexFlowRow_(payload)
    };
  }
  return {
    sheetName: OUDEX_SHEET_NAME,
    headers: OUDEX_HEADERS,
    widths: OUDEX_WIDTHS,
    row: buildOudexRow_(payload)
  };
}

function isOudexFlow_(payload) {
  const product = value_(payload.product).toLowerCase();
  const dbName = value_(payload.db_file_name).toLowerCase();
  const localBase = value_(payload['Base locale']).toLowerCase();
  return product.indexOf('oudex flow') !== -1 ||
    product.indexOf('dossierflow') !== -1 ||
    dbName.indexOf('dossierflow') !== -1 ||
    dbName.indexOf('suivipro') !== -1 ||
    localBase.indexOf('dossierflow') !== -1 ||
    localBase.indexOf('suivipro') !== -1;
}

function getSpreadsheet_() {
  return SpreadsheetApp.openById(SPREADSHEET_ID);
}

function getSheet_(sheetName) {
  const spreadsheet = getSpreadsheet_();
  return spreadsheet.getSheetByName(sheetName) || spreadsheet.insertSheet(sheetName);
}

function ensureSheetLayout_(sheet, headers, widths) {
  const totalColumns = headers.length + 1;
  if (sheet.getMaxColumns() < totalColumns) {
    sheet.insertColumnsAfter(sheet.getMaxColumns(), totalColumns - sheet.getMaxColumns());
  }

  const expected = headers.concat([TECHNICAL_EVENT_HEADER]);
  const current = sheet.getRange(1, 1, 1, totalColumns).getDisplayValues()[0];
  const needsSetup = current.join('|') !== expected.join('|');
  if (!needsSetup) {
    return;
  }

  const header = sheet.getRange(1, 1, 1, totalColumns);
  header.setNumberFormat('@');
  header.setValues([expected]);
  header.setBackground('#1d2b53');
  header.setFontColor('#ffffff');
  header.setFontWeight('bold');
  header.setVerticalAlignment('middle');
  sheet.setRowHeight(1, 30);
  sheet.setFrozenRows(1);
  widths.forEach(function(width, index) {
    sheet.setColumnWidth(index + 1, width);
  });
  sheet.hideColumns(totalColumns);
}

function insertHistoryRow_(sheet, headers, row, eventId) {
  if (isDuplicateEvent_(sheet, headers.length, row, eventId)) {
    return false;
  }

  sheet.insertRowAfter(1);
  const target = sheet.getRange(2, 1, 1, headers.length + 1);
  target.setNumberFormat('@');
  target.setValues([row.map(value_).concat([eventId])]);
  styleDataRow_(sheet, 2, headers.length, row[0]);
  return true;
}

function isDuplicateEvent_(sheet, visibleColumnCount, row, eventId) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return false;
  }

  const eventColumn = visibleColumnCount + 1;
  const idMatch = sheet.getRange(2, eventColumn, lastRow - 1, 1)
    .createTextFinder(eventId)
    .matchEntireCell(true)
    .findNext();
  if (idMatch) {
    return true;
  }

  // Old rows have no event id. Comparing recent visible rows also protects
  // against retries from clients upgraded after the original event was queued.
  const sampleSize = Math.min(lastRow - 1, 250);
  const recentRows = sheet.getRange(2, 1, sampleSize, visibleColumnCount).getDisplayValues();
  const expected = row.map(value_);
  return recentRows.some(function(existing) {
    return existing.every(function(cell, index) {
      return value_(cell) === expected[index];
    });
  });
}

function updateDeviceSummary_(row, eventId) {
  const sheet = getSheet_(OUDEX_DEVICES_SHEET_NAME);
  ensureSheetLayout_(sheet, OUDEX_HEADERS, OUDEX_WIDTHS);
  const deviceId = value_(row[0]);
  if (!deviceId) {
    return;
  }

  const lastRow = sheet.getLastRow();
  if (lastRow >= 2) {
    const match = sheet.getRange(2, 1, lastRow - 1, 1)
      .createTextFinder(deviceId)
      .matchEntireCell(true)
      .findNext();
    if (match) {
      sheet.deleteRow(match.getRow());
    }
  }

  sheet.insertRowAfter(1);
  const target = sheet.getRange(2, 1, 1, OUDEX_HEADERS.length + 1);
  target.setNumberFormat('@');
  target.setValues([row.map(value_).concat([eventId])]);
  styleDataRow_(sheet, 2, OUDEX_HEADERS.length, deviceId);
}

function styleDataRow_(sheet, rowNumber, visibleColumnCount, deviceId) {
  const range = sheet.getRange(rowNumber, 1, 1, visibleColumnCount);
  range.setBackground(deviceColor_(deviceId));
  range.setFontColor('#172033');
  range.setFontWeight('normal');
  range.setVerticalAlignment('middle');
  range.setWrap(false);
  sheet.setRowHeight(rowNumber, 24);
  const durationColumn = columnLetter_(visibleColumnCount);
  sheet.getRangeList([
    'C' + rowNumber + ':D' + rowNumber,
    'F' + rowNumber,
    durationColumn + rowNumber
  ]).setHorizontalAlignment('center');
}

function deviceColor_(deviceId) {
  const text = value_(deviceId);
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = ((hash * 31) + text.charCodeAt(i)) >>> 0;
  }
  return DEVICE_COLORS[hash % DEVICE_COLORS.length];
}

function columnLetter_(columnNumber) {
  let value = Number(columnNumber || 0);
  let result = '';
  while (value > 0) {
    value--;
    result = String.fromCharCode(65 + (value % 26)) + result;
    value = Math.floor(value / 26);
  }
  return result;
}

function buildOudexRow_(payload) {
  const stamp = dateFromPayload_(payload);
  return [
    value_(payload['ID appareil']) || value_(payload.device_id) || value_(payload['Device ID']),
    value_(payload.Appareil) || value_(payload.machine_name) || value_(payload.device_id),
    normalizedDate_(payload.Date, stamp),
    normalizedTime_(payload.Heure, stamp),
    actionText_(payload),
    versionText_(payload),
    value_(payload['Fichier DB Complet']) || value_(payload.data_full_filename),
    value_(payload['Fichier DB - only']) || value_(payload.data_db_only_filename),
    value_(payload['Fichier DB - 7 jours']) || value_(payload.data_recent_filename),
    value_(payload['Duree session']) || value_(payload['Durée session']) || value_(payload.session_duration_text)
  ];
}

function buildOudexFlowRow_(payload) {
  const stamp = dateFromPayload_(payload);
  return [
    value_(payload['ID appareil']) || value_(payload.device_id) || value_(payload['Device ID']),
    value_(payload.Appareil) || value_(payload.machine_name) || value_(payload.device_id),
    normalizedDate_(payload.Date, stamp),
    normalizedTime_(payload.Heure, stamp),
    actionText_(payload),
    versionText_(payload),
    flowDbFile_(payload),
    value_(payload['Base locale']) || value_(payload.db_file_name),
    value_(payload['Duree session']) || value_(payload['Durée session']) || value_(payload.session_duration_text)
  ];
}

function flowDbFile_(payload) {
  return value_(payload['Fichier DB']) ||
    value_(payload['Fichier DB - only']) ||
    value_(payload.data_db_only_filename) ||
    value_(payload.db_file_name) ||
    value_(payload.data_filename_applied);
}

function dateFromPayload_(payload) {
  const candidates = [
    value_(payload.event_time_utc),
    value_(payload.timestamp_utc),
    value_(payload['Timestamp UTC'])
  ];
  for (const item of candidates) {
    if (!item) {
      continue;
    }
    const parsed = new Date(item);
    if (!isNaN(parsed.getTime())) {
      return parsed;
    }
  }
  return new Date();
}

function normalizedDate_(input, fallbackDate) {
  const raw = value_(input);
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(raw)) {
    return raw;
  }
  if (/^\d{4}-\d{2}-\d{2}/.test(raw)) {
    const parsed = new Date(raw);
    if (!isNaN(parsed.getTime())) {
      return Utilities.formatDate(parsed, Session.getScriptTimeZone(), 'dd/MM/yyyy');
    }
  }
  return raw || Utilities.formatDate(fallbackDate, Session.getScriptTimeZone(), 'dd/MM/yyyy');
}

function normalizedTime_(input, fallbackDate) {
  const raw = value_(input);
  if (/^\d{1,2}:\d{2}(:\d{2})?$/.test(raw)) {
    return raw.length === 5 ? raw + ':00' : raw;
  }
  return raw || Utilities.formatDate(fallbackDate, Session.getScriptTimeZone(), 'HH:mm:ss');
}

function versionText_(payload) {
  return value_(payload.Version) ||
    value_(payload.app_version) ||
    value_(payload.app_version_installed) ||
    value_(payload.version);
}

function actionText_(payload) {
  const event = value_(payload.event);
  if (event === 'data_update_applied') {
    const scope = value_(payload.update_scope);
    if (scope === 'data_full') {
      return 'Mise à jour base + pièces réussie';
    }
    if (scope === 'data_recent_attachments') {
      return 'Mise à jour base + pièces 7 jours réussie';
    }
    return 'Mise à jour base sans pièces réussie';
  }
  const action = value_(payload.Action);
  return normalizeAction_(action || event);
}

function normalizeAction_(event) {
  const raw = value_(event);
  const map = {
    app_opened: 'Ouverture du programme',
    Ouverture: 'Ouverture du programme',
    heartbeat: 'Heartbeat',
    Heartbeat: 'Heartbeat',
    app_closed: 'Fermeture du programme',
    Fermeture: 'Fermeture du programme',
    update_available: 'Mise à jour disponible',
    program_update_started: 'Mise à jour programme lancée',
    program_installer_started: 'Mise à jour programme lancée',
    database_update_applied: 'Mise à jour base sans pièces réussie',
    database_update_full_applied: 'Mise à jour base + pièces réussie',
    database_update_recent_applied: 'Mise à jour base + pièces 7 jours réussie',
    data_update_applied: 'Mise à jour base sans pièces réussie',
    'Mise a jour base appliquee': 'Mise à jour base sans pièces réussie',
    telemetry_enabled_from_ui: 'Activation télémétrie',
    telemetry_new_script_test: 'Test télémétrie',
    'Test telemetrie': 'Test télémétrie',
    'Test télémétrie': 'Test télémétrie'
  };
  return map[raw] || raw || 'Action';
}

function eventId_(payload, sheetName, row) {
  const supplied = value_(payload.event_id);
  if (supplied) {
    return supplied;
  }
  const seed = [
    sheetName,
    value_(payload.product),
    value_(payload.device_id),
    value_(payload.event_time_utc),
    value_(payload.event),
    value_(payload.update_scope),
    value_(payload.target_version),
    row.map(value_).join('|')
  ].join('||');
  const digest = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256,
    seed,
    Utilities.Charset.UTF_8
  );
  return 'server-' + digest.map(function(byte) {
    return ('0' + ((byte + 256) % 256).toString(16)).slice(-2);
  }).join('').slice(0, 32);
}

function repairTrackingWorkbook() {
  const lock = LockService.getScriptLock();
  lock.waitLock(25000);
  try {
    const historique = getSheet_(OUDEX_SHEET_NAME);
    const flow = getSheet_(OUDEX_FLOW_SHEET_NAME);
    const historyRows = cleanTrackingRows_(historique, OUDEX_HEADERS.length);
    const flowRows = cleanTrackingRows_(flow, OUDEX_FLOW_HEADERS.length);

    rewriteTrackingSheet_(historique, OUDEX_HEADERS, OUDEX_WIDTHS, historyRows, 'oudex');
    rewriteTrackingSheet_(flow, OUDEX_FLOW_HEADERS, OUDEX_FLOW_WIDTHS, flowRows, 'flow');

    const latestByDevice = {};
    const deviceRows = [];
    historyRows.forEach(function(row) {
      const deviceId = value_(row[0]);
      if (deviceId && !latestByDevice[deviceId]) {
        latestByDevice[deviceId] = true;
        deviceRows.push(row);
      }
    });
    rewriteTrackingSheet_(
      getSheet_(OUDEX_DEVICES_SHEET_NAME),
      OUDEX_HEADERS,
      OUDEX_WIDTHS,
      deviceRows,
      'device'
    );

    const legacy = getSpreadsheet_().getSheetByName(LEGACY_SHEET_NAME);
    if (legacy && !legacy.isSheetHidden()) {
      legacy.hideSheet();
    }
    return {
      historique: historyRows.length,
      oudexFlow: flowRows.length,
      appareils: deviceRows.length
    };
  } finally {
    lock.releaseLock();
  }
}

function cleanTrackingRows_(sheet, visibleColumnCount) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return [];
  }
  const source = sheet.getRange(2, 1, lastRow - 1, visibleColumnCount).getDisplayValues();
  const seen = {};
  const result = [];
  source.forEach(function(inputRow) {
    const row = inputRow.map(function(cell) { return value_(cell).trim(); });
    if (!row.some(function(cell) { return !!cell; })) {
      return;
    }
    row[2] = normalizeLegacyDate_(row[2]);
    row[3] = normalizeLegacyTime_(row[3]);
    row[4] = normalizeAction_(row[4]);
    row[5] = normalizeLegacyVersion_(row[5]);
    if (row[0] === 'codex-test' || row[0] === 'manual-test-device' || row[4] === 'Test télémétrie') {
      return;
    }
    const key = JSON.stringify(row);
    if (!seen[key]) {
      seen[key] = true;
      result.push(row);
    }
  });
  result.sort(function(left, right) {
    return trackingTimestamp_(right) - trackingTimestamp_(left);
  });
  return result;
}

function rewriteTrackingSheet_(sheet, headers, widths, rows, prefix) {
  const totalColumns = headers.length + 1;
  const filter = sheet.getFilter();
  if (filter) {
    filter.remove();
  }
  sheet.setFrozenRows(0);
  if (sheet.getMaxColumns() < totalColumns) {
    sheet.insertColumnsAfter(sheet.getMaxColumns(), totalColumns - sheet.getMaxColumns());
  } else if (sheet.getMaxColumns() > totalColumns) {
    sheet.deleteColumns(totalColumns + 1, sheet.getMaxColumns() - totalColumns);
  }
  if (sheet.getMaxRows() > 1) {
    sheet.deleteRows(2, sheet.getMaxRows() - 1);
  }
  const desiredRows = Math.max(100, rows.length + 26);
  sheet.insertRowsAfter(1, desiredRows - 1);

  const allHeaders = headers.concat([TECHNICAL_EVENT_HEADER]);
  const headerRange = sheet.getRange(1, 1, 1, totalColumns);
  headerRange.setNumberFormat('@').setValues([allHeaders]);
  headerRange
    .setBackground('#1d2b53')
    .setFontColor('#ffffff')
    .setFontWeight('bold')
    .setHorizontalAlignment('center')
    .setVerticalAlignment('middle')
    .setWrap(false);
  sheet.setRowHeight(1, 30);
  sheet.setFrozenRows(1);

  if (rows.length) {
    const values = rows.map(function(row) {
      return row.concat([eventId_({}, prefix, row)]);
    });
    const target = sheet.getRange(2, 1, rows.length, totalColumns);
    target.setNumberFormat('@').setValues(values);
    const visible = sheet.getRange(2, 1, rows.length, headers.length);
    visible
      .setFontColor('#172033')
      .setFontWeight('normal')
      .setHorizontalAlignment('left')
      .setVerticalAlignment('middle')
      .setWrap(false);
    visible.setBackgrounds(rows.map(function(row) {
      return Array(headers.length).fill(deviceColor_(row[0]));
    }));
    sheet.getRange(2, 3, rows.length, 2).setHorizontalAlignment('center');
    sheet.getRange(2, 6, rows.length, 1).setHorizontalAlignment('center');
    sheet.getRange(2, headers.length, rows.length, 1).setHorizontalAlignment('center');
    sheet.setRowHeights(2, rows.length, 24);
    sheet.getRange(1, 1, rows.length + 1, headers.length).createFilter();
  }

  widths.forEach(function(width, index) {
    sheet.setColumnWidth(index + 1, width);
  });
  sheet.hideColumns(totalColumns);
}

function normalizeLegacyDate_(input) {
  const raw = value_(input).trim();
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(raw)) {
    return raw;
  }
  if (/^\d{5}(\.0+)?$/.test(raw)) {
    const date = new Date(Date.UTC(1899, 11, 30) + Number(raw) * 86400000);
    return pad2_(date.getUTCDate()) + '/' + pad2_(date.getUTCMonth() + 1) + '/' + date.getUTCFullYear();
  }
  return raw;
}

function normalizeLegacyTime_(input) {
  const raw = value_(input).trim().replace(',', '.');
  if (/^\d{1,2}:\d{2}(:\d{2})?$/.test(raw)) {
    return raw.length === 5 ? raw + ':00' : raw;
  }
  const numeric = Number(raw);
  if (!isNaN(numeric) && numeric >= 0 && numeric < 1) {
    const total = Math.round(numeric * 86400) % 86400;
    return pad2_(Math.floor(total / 3600)) + ':' +
      pad2_(Math.floor((total % 3600) / 60)) + ':' + pad2_(total % 60);
  }
  return value_(input).trim();
}

function normalizeLegacyVersion_(input) {
  const raw = value_(input).trim();
  if (/^\d{5}$/.test(raw)) {
    const date = new Date(Date.UTC(1899, 11, 30) + Number(raw) * 86400000);
    const year = date.getUTCFullYear();
    if (year >= 2000 && year <= 2099) {
      return date.getUTCDate() + '.' + (date.getUTCMonth() + 1) + '.' + (year - 2000);
    }
  }
  return raw;
}

function trackingTimestamp_(row) {
  const date = value_(row[2]).match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  const time = value_(row[3]).match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
  if (!date) {
    return 0;
  }
  return Date.UTC(
    Number(date[3]), Number(date[2]) - 1, Number(date[1]),
    time ? Number(time[1]) : 0,
    time ? Number(time[2]) : 0,
    time ? Number(time[3] || 0) : 0
  );
}

function pad2_(value) {
  return ('0' + Number(value || 0)).slice(-2);
}

function setupTrackingWorkbook() {
  const historique = getSheet_(OUDEX_SHEET_NAME);
  const appareils = getSheet_(OUDEX_DEVICES_SHEET_NAME);
  const flow = getSheet_(OUDEX_FLOW_SHEET_NAME);
  ensureSheetLayout_(historique, OUDEX_HEADERS, OUDEX_WIDTHS);
  ensureSheetLayout_(appareils, OUDEX_HEADERS, OUDEX_WIDTHS);
  ensureSheetLayout_(flow, OUDEX_FLOW_HEADERS, OUDEX_FLOW_WIDTHS);
  const legacy = getSpreadsheet_().getSheetByName(LEGACY_SHEET_NAME);
  if (legacy && !legacy.isSheetHidden()) {
    legacy.hideSheet();
  }
}

function value_(input) {
  if (input === null || input === undefined) {
    return '';
  }
  return String(input);
}

function json_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
