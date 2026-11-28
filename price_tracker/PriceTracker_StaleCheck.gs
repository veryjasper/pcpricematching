/**
 * PriceTracker_StaleCheck.gs (v2.6 — 雲端與本地端異常價防呆對齊版)
 * 檢查單一賣場狀態並回傳是否允許觸發階段二 3C 先導卡重編譯
 * @param {Object} item - { url, channel, prevOosStreak, listPrice, instantDiscount, verifiedCoupon }
 */
const MIN_SANE_NET_PRICE_GS = 10000;
const MAX_SANE_NET_PRICE_GS = 120000;

function evaluateListingStatus(item) {
  const result = {
    status: 'STALE_LINK',
    oosStreak: Number(item.prevOosStreak || 0),
    netPrice: null,
    canCompileCard: false,
    reason: ''
  };

  try {
    const response = UrlFetchApp.fetch(item.url, {
      muteHttpExceptions: true,
      followRedirects: true,
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
      }
    });

    const code = response.getResponseCode();
    const html = response.getContentText('UTF-8');

    // 第 1 層：HTTP 狀態碼異常
    if (code === 404 || code >= 500) {
      result.reason = `HTTP_${code}`;
      return result;
    }

    // 第 2 層：下架 / 停售 / 導向首頁關鍵字判定
    const stalePatterns = [
      /商品已下架/,
      /查無此商品/,
      /此商品不存在/,
      /PROD_NOT_FOUND/i,
      /<title>\s*momo購物網\s*<\/title>/i
    ];
    if (stalePatterns.some(rx => rx.test(html))) {
      result.reason = 'DOM_STALE_MATCH';
      return result;
    }

    // 第 3 層：缺貨 / 補貨中判定
    const oosPatterns = [/售完補貨中/, /補貨中/, /暫無庫存/, /已售完/];
    const hasBuyBtn = /(加入購物車|直接購買|btn_addcart|buyNow)/i.test(html);

    if (oosPatterns.some(rx => rx.test(html)) || !hasBuyBtn) {
      result.oosStreak += 1;
      if (result.oosStreak >= 3) {
        result.status = 'STALE_LINK';
        result.reason = `OOS_STREAK_${result.oosStreak}_UPGRADED_TO_STALE`;
      } else {
        result.status = 'OUT_OF_STOCK';
        result.reason = `OOS_STREAK_${result.oosStreak}`;
      }
      return result;
    }

    // 有效賣場：計算實付淨價（明確排除 P 幣／紅利點數回饋）
    const listPrice = Number(item.listPrice || 0);
    const instantDiscount = Number(item.instantDiscount || 0);
    const verifiedCoupon = Number(item.verifiedCoupon || 0);

    if (listPrice <= 0) {
      result.status = 'OUT_OF_STOCK';
      result.reason = 'INVALID_PRICE_PARSE';
      return result;
    }

    const netPrice = Math.max(0, listPrice - instantDiscount - verifiedCoupon);
    if (netPrice < MIN_SANE_NET_PRICE_GS || netPrice > MAX_SANE_NET_PRICE_GS) {
      result.status = 'OUT_OF_STOCK';
      result.netPrice = netPrice;
      result.canCompileCard = false;
      result.reason = 'PRICE_OUT_OF_SANE_RANGE';
      return result;
    }

    result.status = 'ACTIVE';
    result.oosStreak = 0;
    result.netPrice = netPrice;
    result.canCompileCard = true;
    result.reason = 'OK';
    return result;

  } catch (err) {
    result.status = 'OUT_OF_STOCK';
    result.reason = `FETCH_ERROR: ${err.message}`;
    return result;
  }
}
