/**
 * PriceTracker_AutoFetch.gs (Round 8 — 指數退避重試容錯強化版)
 * 統一入口：依網址或通路名稱自動擷取商品名稱與售價
 * @param {string} url - 商品賣場連結
 * @param {string} [channelHint] - 可選，'PChome' 或 'momo'
 * @param {Object} [retryConfig] - 可選，{ maxRetries: 3, baseDelayMs: 600 }
 * @return {Object} { ok, channel, title, listPrice, source, error, attempts, retriesUsed }
 */
function fetchListingPrice(url, channelHint, retryConfig) {
  const cleanUrl = String(url || '').trim();
  const hint = String(channelHint || '').toLowerCase();
  const cfg = Object.assign({ maxRetries: 3, baseDelayMs: 600 }, retryConfig || {});

  if (hint.includes('pchome') || /pchome\.com\.tw/i.test(cleanUrl)) {
    return fetchPChomePrice_(cleanUrl, cfg);
  }
  if (hint.includes('momo') || /momoshop\.com\.tw/i.test(cleanUrl)) {
    return fetchMomoPrice_(cleanUrl, cfg);
  }

  return {
    ok: false,
    channel: channelHint || 'UNKNOWN',
    title: '',
    listPrice: null,
    source: 'UNSUPPORTED',
    error: '目前僅支援 PChome 24h 與 momo 網址',
    attempts: 0,
    retriesUsed: 0
  };
}

/**
 * 帶指數退避與隨機抖動（Exponential Backoff + Jitter）的 HTTP 擷取器
 * 針對 HTTP 429、5xx 與暫時性網路錯誤自動重試；404 等明確失效直接回傳不重試
 */
function fetchWithExponentialBackoff_(url, options, maxRetries, baseDelayMs) {
  const maxAttempts = Math.max(1, Number(maxRetries || 3) + 1);
  const baseMs = Math.max(100, Number(baseDelayMs || 600));
  const fetchOpts = Object.assign({ muteHttpExceptions: true }, options || {});

  let lastError = '';
  let lastCode = 0;

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    try {
      const resp = UrlFetchApp.fetch(url, fetchOpts);
      const code = resp.getResponseCode();
      lastCode = code;

      // 成功或不可重試之 4xx（除 429 限流外）立即回傳
      if (code === 200 || (code >= 400 && code < 500 && code !== 429)) {
        return {
          ok: code === 200,
          response: resp,
          statusCode: code,
          attempts: attempt,
          retriesUsed: attempt - 1,
          error: code === 200 ? '' : `HTTP_${code}`
        };
      }

      lastError = `HTTP_${code}`;
    } catch (err) {
      lastError = `FETCH_EXCEPTION: ${err && err.message ? err.message : String(err)}`;
    }

    if (attempt < maxAttempts) {
      const jitter = Math.floor(Math.random() * 250);
      const waitMs = Math.min(10000, baseMs * Math.pow(2, attempt - 1) + jitter);
      Utilities.sleep(waitMs);
    }
  }

  return {
    ok: false,
    response: null,
    statusCode: lastCode,
    attempts: maxAttempts,
    retriesUsed: maxAttempts - 1,
    error: `${lastError} (exhausted ${maxAttempts} attempts)`
  };
}

function fetchPChomePrice_(url, cfg) {
  const match = url.match(/\/prod\/([A-Za-z0-9\-]+)/);
  if (!match) {
    return {
      ok: false, channel: 'PChome', title: '', listPrice: null,
      source: 'REGEX', error: '無法從網址解析 PChome 商品編號',
      attempts: 0, retriesUsed: 0
    };
  }

  const prodId = match[1];
  const apiUrl = `https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod/${encodeURIComponent(prodId)}&fields=Name,Price`;
  const req = fetchWithExponentialBackoff_(apiUrl, { muteHttpExceptions: true }, cfg.maxRetries, cfg.baseDelayMs);

  if (!req.ok || !req.response) {
    return {
      ok: false, channel: 'PChome', title: '', listPrice: null,
      source: 'API', error: req.error || `HTTP_${req.statusCode}`,
      attempts: req.attempts, retriesUsed: req.retriesUsed
    };
  }

  try {
    const data = JSON.parse(req.response.getContentText('UTF-8'));
    const key = Object.keys(data)[0];
    if (!key || !data[key] || !data[key].Price) {
      return {
        ok: false, channel: 'PChome', title: '', listPrice: null,
        source: 'API', error: 'API 回傳無效或商品已下架',
        attempts: req.attempts, retriesUsed: req.retriesUsed
      };
    }

    const item = data[key];
    const price = Number(item.Price.P || item.Price.M || 0);
    if (!Number.isFinite(price) || price <= 0) {
      return {
        ok: false, channel: 'PChome', title: item.Name || '', listPrice: null,
        source: 'API', error: '價格數值異常',
        attempts: req.attempts, retriesUsed: req.retriesUsed
      };
    }

    return {
      ok: true,
      channel: 'PChome',
      title: String(item.Name || '').trim(),
      listPrice: price,
      source: 'PCHOME_API_V2',
      error: '',
      attempts: req.attempts,
      retriesUsed: req.retriesUsed
    };
  } catch (err) {
    return {
      ok: false, channel: 'PChome', title: '', listPrice: null,
      source: 'API', error: err.message,
      attempts: req.attempts, retriesUsed: req.retriesUsed
    };
  }
}

function fetchMomoPrice_(url, cfg) {
  const req = fetchWithExponentialBackoff_(
    url,
    {
      muteHttpExceptions: true,
      followRedirects: true,
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36'
      }
    },
    cfg.maxRetries,
    cfg.baseDelayMs
  );

  if (!req.ok || !req.response) {
    return {
      ok: false, channel: 'momo', title: '', listPrice: null,
      source: 'HTML', error: req.error || `HTTP_${req.statusCode}`,
      attempts: req.attempts, retriesUsed: req.retriesUsed
    };
  }

  try {
    const html = req.response.getContentText('UTF-8');

    const ldMatches = html.matchAll(/<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi);
    for (const m of ldMatches) {
      try {
        const json = JSON.parse(m[1].trim());
        const node = Array.isArray(json) ? json.find(x => x['@type'] === 'Product') : json;
        if (node && node['@type'] === 'Product' && node.offers) {
          const offer = Array.isArray(node.offers) ? node.offers[0] : node.offers;
          const p = parseNumericPrice_(offer.price);
          if (p > 0) {
            return {
              ok: true,
              channel: 'momo',
              title: String(node.name || '').trim(),
              listPrice: p,
              source: 'MOMO_JSON_LD',
              error: '',
              attempts: req.attempts,
              retriesUsed: req.retriesUsed
            };
          }
        }
      } catch (_) {}
    }

    const metaPrice = html.match(/property=["']product:price:amount["'][^>]*content=["']([\d,\.]+)["']/i)
      || html.match(/content=["']([\d,\.]+)["'][^>]*property=["']product:price:amount["']/i);
    if (metaPrice) {
      const p = parseNumericPrice_(metaPrice[1]);
      if (p > 0) {
        return {
          ok: true, channel: 'momo', title: extractHtmlTitle_(html), listPrice: p,
          source: 'MOMO_META', error: '', attempts: req.attempts, retriesUsed: req.retriesUsed
        };
      }
    }

    const domPrice = html.match(/id=["']goodsPrice["'][^>]*value=["']([\d,\.]+)["']/i)
      || html.match(/class=["'][^"']*seoPrice[^"']*["'][^>]*>\s*([\d,]+)/i);
    if (domPrice) {
      const p = parseNumericPrice_(domPrice[1]);
      if (p > 0) {
        return {
          ok: true, channel: 'momo', title: extractHtmlTitle_(html), listPrice: p,
          source: 'MOMO_DOM_REGEX', error: '', attempts: req.attempts, retriesUsed: req.retriesUsed
        };
      }
    }

    return {
      ok: false, channel: 'momo', title: extractHtmlTitle_(html), listPrice: null,
      source: 'MOMO_NONE', error: '三層解析皆無法取得有效價格',
      attempts: req.attempts, retriesUsed: req.retriesUsed
    };
  } catch (err) {
    return {
      ok: false, channel: 'momo', title: '', listPrice: null,
      source: 'HTML', error: err.message,
      attempts: req.attempts, retriesUsed: req.retriesUsed
    };
  }
}

function parseNumericPrice_(raw) {
  const cleaned = String(raw || '').replace(/[^\d.]/g, '');
  const num = Number(cleaned);
  return Number.isFinite(num) && num > 0 ? Math.round(num) : 0;
}

function extractHtmlTitle_(html) {
  const m = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return m ? m[1].replace(/\s+/g, ' ').trim() : '';
}
