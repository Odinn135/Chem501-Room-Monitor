const SHEET_KEY = 'THIS IS WHERE YOU PUT YOUR SHEETS KEY :)';
const HEADERS = ['time', 'device', 'temp_C', 'humidity_pct', 'eCO2_ppm', 'gas_accuracy'];
const TIMEZONE = 'Europe/London';

// Find a tab by name, or create it (with headers) if it doesn't exist yet
function getOrCreateTab(ss, name) {
  let sheet = ss.getSheetByName(name);
  if (!sheet) {
    sheet = ss.insertSheet(name, ss.getNumSheets());   
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
  }
  return sheet;
}

function doGet(e) {
  const p = e.parameter;
  if (p.key !== SHEET_KEY) {
    return ContentService.createTextOutput('wrong key');
  }

  // Python asks for ?action=csv to then send back the whole 'all' tab as CSV
  if (p.action === 'csv') {
    const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('all');
    const values = sheet.getDataRange().getDisplayValues();
    const csv = values
      .map(r => r.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(','))
      .join('\n');
    return ContentService.createTextOutput(csv).setMimeType(ContentService.MimeType.CSV);
  }

 // Save the reading to today's tab and the 'all' tab (locked so two boards can't mess up eachothers readings :) )
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);

  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const now = new Date();
    const row = [now, p.device, Number(p.temp), Number(p.hum), Number(p.co2), Number(p.acc)];

    const today = Utilities.formatDate(now, TIMEZONE, 'yyyy-MM-dd');   // e.g. 2026-11-21
    getOrCreateTab(ss, today).appendRow(row);   // one tab per day
    getOrCreateTab(ss, 'all').appendRow(row);   // everything together, for easy download

    return ContentService.createTextOutput('ok');
  } finally {
    lock.releaseLock();
  }
}