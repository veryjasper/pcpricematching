/**
 * PriceTracker_BatchRunner.gs (Round 8 — 容錯隔離與 Execution_Log 稽核分頁強化版)
 */
const SHEET_NAME = 'Laptop_Price_Track';
const EXECUTION_LOG_SHEET = 'Execution_Log';

const COL = {
  FINGERPRINT: 1,      // A: 複合硬體指紋
  CHANNEL: 2,          // B: 通路 (PChome / momo)
  URL: 3,              // C: 賣場連結
  LIST_PRICE: 4,       // D: 標價
  INSTANT_DISC: 5,     // E: 結帳現折
  VERIFIED_COUPON: 6,  // F: 確定可領折價券
  NET_PRICE: 7,        // G: 實付淨價 (輸出，嚴格排除 P 幣／紅利)
  STATUS: 8,           // H: 狀態 (ACTIVE / OUT_OF_STOCK / STALE_LINK)
  OOS_STREAK: 9,       // I: 連續缺貨輪數 (輸出)
  CAN_COMPILE: 10,     // J: 允許重編譯先導卡 (TRUE/FALSE)
  REASON: 11,          // K: 判定原因 (輸出)
  UPDATED_AT: 12       // L: 最後檢查時間 (輸出)
};

function ensureExecutionLogSheet_(ss) {
  let logSheet = ss.getSheetByName(EXECUTION_LOG_SHEET);
  if (!logSheet) {
    logSheet = ss.insertSheet(EXECUTION_LOG_SHEET);
    const headers = [
      'Run_ID',
      'Started_At',
      'Finished_At',
      'Duration_Ms',
      'Total_Rows',
      'Active_Count',
      'OOS_Count',
      'Stale_Count',
      'Total_Retries',
      'Fetch_Errors',
      'Run_Status',
      'Notes'
    ];
    logSheet.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold').setBackground('#f1f5f9');
    logSheet.setFrozenRows(1);
  }
  return logSheet;
}

function appendExecutionLog_(ss, summary) {
  const logSheet = ensureExecutionLogSheet_(ss);
  logSheet.appendRow([
    summary.runId,
    summary.startedAt,
    summary.finishedAt,
    summary.durationMs,
    summary.totalRows,
    summary.activeCount,
    summary.oosCount,
    summary.staleCount,
    summary.totalRetries,
    summary.fetchErrors,
    summary.runStatus,
    summary.notes
  ]);
}

function runDailyPriceCheck() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(SHEET_NAME);
  if (!sheet) throw new Error(`找不到工作表：${SHEET_NAME}`);

  const startedDate = new Date();
  const runId = `RUN_${Utilities.formatDate(startedDate, 'Asia/Taipei', 'yyyyMMdd_HHmmss')}`;
  const startedAt = Utilities.formatDate(startedDate, 'Asia/Taipei', 'yyyy-MM-dd HH:mm:ss');

  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    appendExecutionLog_(ss, {
      runId,
      startedAt,
      finishedAt: startedAt,
      durationMs: 0,
      totalRows: 0,
      activeCount: 0,
      oosCount: 0,
      staleCount: 0,
      totalRetries: 0,
      fetchErrors: 0,
      runStatus: 'EMPTY_SKIPPED',
      notes: '工作表無資料列'
    });
    return;
  }

  const dataRange = sheet.getRange(2, 1, lastRow - 1, COL.UPDATED_AT);
  const rows = dataRange.getValues();
  const staleAlerts = [];
  const rowErrors = [];
  const nowStr = startedAt;

  let totalRows = 0;
  let activeCount = 0;
  let oosCount = 0;
  let staleCount = 0;
  let totalRetries = 0;
  let fetchErrors = 0;

  const statusColors = {
    ACTIVE: '#e6f4ea',
    OUT_OF_STOCK: '#fef7e0',
    STALE_LINK: '#fce8e6'
  };

  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const url = String(row[COL.URL - 1] || '').trim();
    if (!url) continue;
    totalRows += 1;

    try {
      if (typeof fetchListingPrice === 'function') {
        const fetched = fetchListingPrice(url, row[COL.CHANNEL - 1], { maxRetries: 3, baseDelayMs: 600 });
        totalRetries += Number(fetched.retriesUsed || 0);
        if (fetched.ok) {
          row[COL.LIST_PRICE - 1] = fetched.listPrice;
        } else {
          fetchErrors += 1;
        }
      }

      const item = {
        url: url,
        channel: row[COL.CHANNEL - 1],
        prevOosStreak: row[COL.OOS_STREAK - 1],
        listPrice: row[COL.LIST_PRICE - 1],
        instantDiscount: row[COL.INSTANT_DISC - 1],
        verifiedCoupon: row[COL.VERIFIED_COUPON - 1]
      };

      const res = evaluateListingStatus(item);

      row[COL.NET_PRICE - 1] = res.netPrice !== null ? res.netPrice : row[COL.NET_PRICE - 1];
      row[COL.STATUS - 1] = res.status;
      row[COL.OOS_STREAK - 1] = res.oosStreak;
      row[COL.CAN_COMPILE - 1] = res.canCompileCard;
      row[COL.REASON - 1] = res.reason;
      row[COL.UPDATED_AT - 1] = nowStr;

      if (res.status === 'ACTIVE') activeCount += 1;
      else if (res.status === 'OUT_OF_STOCK') oosCount += 1;
      else if (res.status === 'STALE_LINK') staleCount += 1;

      const statusCell = sheet.getRange(i + 2, COL.STATUS);
      statusCell.setBackground(statusColors[res.status] || '#ffffff');

      if (res.status === 'STALE_LINK') {
        staleAlerts.push(`- ${row[COL.FINGERPRINT - 1]} (${item.channel}) | 原因: ${res.reason}\n  連結: ${url}`);
      }
    } catch (rowErr) {
      fetchErrors += 1;
      const errMsg = `ROW_EXCEPTION: ${rowErr && rowErr.message ? rowErr.message : String(rowErr)}`;
      row[COL.REASON - 1] = errMsg;
      row[COL.UPDATED_AT - 1] = nowStr;
      rowErrors.push(`Row ${i + 2}: ${errMsg}`);
    }

    Utilities.sleep(800);
  }

  dataRange.setValues(rows);

  const finishedDate = new Date();
  const finishedAt = Utilities.formatDate(finishedDate, 'Asia/Taipei', 'yyyy-MM-dd HH:mm:ss');
  const durationMs = finishedDate.getTime() - startedDate.getTime();
  const runStatus = rowErrors.length > 0 ? 'COMPLETED_WITH_ERRORS' : 'SUCCESS';
  const notes = rowErrors.length > 0
    ? rowErrors.slice(0, 5).join(' | ')
    : `完成檢查：ACTIVE=${activeCount}, OOS=${oosCount}, STALE=${staleCount}`;

  appendExecutionLog_(ss, {
    runId,
    startedAt,
    finishedAt,
    durationMs,
    totalRows,
    activeCount,
    oosCount,
    staleCount,
    totalRetries,
    fetchErrors,
    runStatus,
    notes
  });

  if (staleAlerts.length > 0) {
    const recipient = Session.getActiveUser().getEmail();
    if (recipient) {
      MailApp.sendEmail({
        to: recipient,
        subject: `[筆電追蹤警示][${runId}] 偵測到 ${staleAlerts.length} 筆 STALE_LINK 阻擋先導卡重編譯`,
        body: `執行編號：${runId}\n檢查時間：${nowStr}\n統計：ACTIVE ${activeCount} / OOS ${oosCount} / STALE ${staleCount}（重試 ${totalRetries} 次）\n\n以下賣場已判定為停售或連續缺貨達標，請補入現行賣場連結：\n\n${staleAlerts.join('\n\n')}`
      });
    }
  }
}
