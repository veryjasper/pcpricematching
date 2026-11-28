/**
 * PriceTracker_Setup.gs (v2.0 維運強化版)
 * 提供 Google Sheets 自訂選單、一鍵初始化 A–L 欄與 Execution_Log、
 * 每日台北時間排程安裝／移除，以及匯出相容本地管線之 JSON。
 */

const VALID_MODELS_GS = ['16IMH10', '16AKP10', 'ThinkBook16G8', 'OmniBook3_16'];

function onOpen() {
  const ui = SpreadsheetApp.getUi();
  ui.createMenu('筆電 #2 追蹤系統')
    .addItem('1. 初始化工作表 (A–L 欄 + Execution_Log)', 'initializeTrackerWorkbook')
    .addItem('2. 立即執行每日查價 (runDailyPriceCheck)', 'runDailyPriceCheck')
    .addSeparator()
    .addItem('3. 安裝每日 09:00 台北時間自動排程', 'installDailyTrigger')
    .addItem('4. 移除所有每日自動排程', 'removeDailyTriggers')
    .addSeparator()
    .addItem('5. 匯出追蹤表為 JSON（相容先導卡管線）', 'showExportedJsonDialog')
    .addToUi();
}

function initializeTrackerWorkbook() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let trackSheet = ss.getSheetByName(SHEET_NAME);

  const headers = [
    'Fingerprint',
    'Channel',
    'URL',
    'List_Price',
    'Instant_Discount',
    'Verified_Coupon',
    'Net_Price',
    'Status',
    'OOS_Streak',
    'Can_Compile_Card',
    'Reason',
    'Updated_At'
  ];

  if (!trackSheet) {
    trackSheet = ss.insertSheet(SHEET_NAME);
  }

  if (trackSheet.getLastRow() === 0) {
    trackSheet.getRange(1, 1, 1, headers.length)
      .setValues([headers])
      .setFontWeight('bold')
      .setBackground('#e2e8f0');
    trackSheet.setFrozenRows(1);

    const seedRows = [
      [
        '16IMH10_83JM001KTW_U5-225H_16G_1T_100sRGB_PChome', 'PChome',
        'https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10', 29900, 0, 0,
        29900, 'ACTIVE', 0, true, 'SEED', ''
      ],
      [
        '16AKP10_83JR000PTW_R7-AI350_24G_1T_100sRGB_momo', 'momo',
        'https://www.momoshop.com.tw/goods/GoodsDetail.jsp?i_code=EXAMPLE16AKP10', 31900, 0, 0,
        31900, 'ACTIVE', 0, true, 'SEED', ''
      ]
    ];
    trackSheet.getRange(2, 1, seedRows.length, headers.length).setValues(seedRows);
  }

  // 設定 Status 欄位資料驗證
  const statusRule = SpreadsheetApp.newDataValidation()
    .requireValueInList(['ACTIVE', 'OUT_OF_STOCK', 'STALE_LINK'], true)
    .setAllowInvalid(false)
    .build();
  trackSheet.getRange(2, COL.STATUS, 200, 1).setDataValidation(statusRule);

  // 確保 Execution_Log 存在
  if (typeof ensureExecutionLogSheet_ === 'function') {
    ensureExecutionLogSheet_(ss);
  }

  return { ok: true, sheet: SHEET_NAME };
}

function installDailyTrigger(hourTaipei) {
  const targetHour = Number.isFinite(Number(hourTaipei)) ? Number(hourTaipei) : 9;
  removeDailyTriggers();
  ScriptApp.newTrigger('runDailyPriceCheck')
    .timeBased()
    .inTimezone('Asia/Taipei')
    .everyDays(1)
    .atHour(targetHour)
    .create();
  return { ok: true, handler: 'runDailyPriceCheck', hourTaipei: targetHour };
}

function removeDailyTriggers() {
  const triggers = ScriptApp.getProjectTriggers();
  let removed = 0;
  for (let i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === 'runDailyPriceCheck') {
      ScriptApp.deleteTrigger(triggers[i]);
      removed += 1;
    }
  }
  return { ok: true, removed };
}

function exportTrackSheetToJson() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(SHEET_NAME);
  if (!sheet || sheet.getLastRow() < 2) return '[]';

  const rows = sheet.getRange(2, 1, sheet.getLastRow() - 1, COL.UPDATED_AT).getValues();
  const items = [];

  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const fp = String(r[COL.FINGERPRINT - 1] || '').trim();
    const url = String(r[COL.URL - 1] || '').trim();
    if (!fp || !url) continue;

    // 解析複合指紋：{ModelCode}_{MPN}_{CPU}_{RAM}G_{SSD}T_{PanelSpec}_{Channel}[_CUSTOM]
    const isCustom = fp.endsWith('_CUSTOM');
    const cleanFp = isCustom ? fp.slice(0, -7) : fp;
    const matchedModel = VALID_MODELS_GS.find(m => cleanFp.startsWith(m + '_')) || cleanFp.split('_')[0];
    const rest = cleanFp.startsWith(matchedModel + '_')
      ? cleanFp.slice(matchedModel.length + 1).split('_')
      : cleanFp.split('_').slice(1);

    const listPrice = Number(r[COL.LIST_PRICE - 1] || 0);
    const instantDisc = Number(r[COL.INSTANT_DISC - 1] || 0);
    const verifiedCoupon = Number(r[COL.VERIFIED_COUPON - 1] || 0);
    // 嚴格排除 P 幣／紅利回饋
    const netPrice = Math.max(0, Math.round(listPrice - instantDisc - verifiedCoupon));

    items.push({
      fingerprint: fp,
      model_code: matchedModel,
      mpn: rest[0] || 'UNKNOWN',
      cpu: rest[1] || '',
      ram_gb: parseInt(String(rest[2] || '16').replace(/[^\d]/g, ''), 10) || 16,
      ssd_tb: String(rest[3] || '1').replace(/[^\d.]/g, '') || '1',
      panel_gamut: rest[4] || '100sRGB',
      channel: String(r[COL.CHANNEL - 1] || rest[5] || '').trim(),
      list_price: listPrice,
      instant_discount: instantDisc,
      verified_coupon: verifiedCoupon,
      net_price: Number(r[COL.NET_PRICE - 1]) || netPrice,
      is_custom_upgrade: isCustom,
      warranty_months: 24,
      tax_included: true,
      status: String(r[COL.STATUS - 1] || 'ACTIVE').trim().toUpperCase(),
      can_compile_card: Boolean(r[COL.CAN_COMPILE - 1]),
      url: url
    });
  }

  return JSON.stringify(items, null, 2);
}

function showExportedJsonDialog() {
  const jsonStr = exportTrackSheetToJson();
  const escaped = jsonStr.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const html = HtmlService.createHtmlOutput(
    `<div style="font-family:system-ui,sans-serif;padding:8px;">
      <p style="margin:0 0 8px;font-size:13px;">可直接貼入 <code>scorer_app.html</code> 或儲存為 <code>laptops_input.json</code> 執行本地先導卡編排：</p>
      <textarea style="width:100%;height:320px;font-family:monospace;font-size:12px;">${escaped}</textarea>
    </div>`
  ).setWidth(620).setHeight(400);
  SpreadsheetApp.getUi().showModalDialog(html, '匯出追蹤表 JSON');
}
