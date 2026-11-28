(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.ScoringEngine = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const DEFAULT_KEYS = ['R1', 'R2', 'R3', 'R4', 'R5'];

  const SCENARIO_TEMPLATES = {
    tw_ca_flight: {
      name: '台加機票 R1–R5 預設',
      criteria: {
        R1: { label: '含稅總票價 (TWD)', direction: 'min' },
        R2: { label: '總飛行與轉機時間 (小時)', direction: 'min' },
        R3: { label: '託運行李與改退彈性 (1-10)', direction: 'max' },
        R4: { label: '轉機次數', direction: 'min' },
        R5: { label: '出發/抵達時段友善度 (1-10)', direction: 'max' }
      },
      weights: { R1: 35, R2: 25, R3: 20, R4: 10, R5: 10 }
    },
    laptop_compare: {
      name: '筆電 #2 候選機評分預設',
      criteria: {
        R1: { label: '實付淨價 (TWD)', direction: 'min' },
        R2: { label: '記憶體容量 (GB)', direction: 'max' },
        R3: { label: 'SSD 容量 (TB)', direction: 'max' },
        R4: { label: '保固月數', direction: 'max' },
        R5: { label: '螢幕與介面綜合評分 (1-10)', direction: 'max' }
      },
      weights: { R1: 40, R2: 20, R3: 15, R4: 15, R5: 10 }
    }
  };

  function normalizeWeights(rawWeights, keys = DEFAULT_KEYS) {
    if (!rawWeights || typeof rawWeights !== 'object') {
      throw new Error('缺少 weights 物件');
    }

    let total = 0;
    const parsed = {};
    for (const k of keys) {
      const v = Number(rawWeights[k]);
      if (!Number.isFinite(v) || v < 0) {
        throw new Error(`權重 ${k} 數值無效`);
      }
      parsed[k] = v;
      total += v;
    }
    if (total <= 0) throw new Error('權重總和不可為 0');

    const normalized = {};
    let running = 0;
    keys.forEach((k, idx) => {
      if (idx === keys.length - 1) {
        normalized[k] = Number((100 - running).toFixed(2));
      } else {
        const val = Number(((parsed[k] / total) * 100).toFixed(2));
        normalized[k] = val;
        running += val;
      }
    });

    return {
      weights: normalized,
      rawTotal: Number(total.toFixed(2)),
      wasNormalized: Math.abs(total - 100) > 0.001
    };
  }

  function extractLaptopImportRows(parsed) {
    if (Array.isArray(parsed)) {
      return parsed;
    }
    if (parsed && typeof parsed === 'object' && Array.isArray(parsed.cards)) {
      const activeCards = parsed.cards.map((c) => Object.assign({
        status: 'ACTIVE',
        can_compile_card: true,
        is_custom_upgrade: false,
        tax_included: true
      }, c));
      const blockedRows = Array.isArray(parsed.blocked)
        ? parsed.blocked.map((b) => {
            const reasons = Array.isArray(b.block_reasons) ? b.block_reasons : [];
            return Object.assign({
              mpn: 'BLOCKED',
              cpu: '',
              ram_gb: 0,
              ssd_tb: 0,
              panel_gamut: '100sRGB',
              warranty_months: 0,
              net_price: 0,
              tax_included: true,
              is_custom_upgrade: reasons.includes('CUSTOM_UPGRADE_EXCLUDED'),
              status: reasons.includes('STATUS_STALE_LINK') ? 'STALE_LINK' : 'OUT_OF_STOCK',
              can_compile_card: false
            }, b);
          })
        : [];
      return activeCards.concat(blockedRows);
    }
    throw new Error('筆電清單 JSON 必須為陣列，或包含 cards 陣列的 dashboard_bundle.json / pilot_cards.json');
  }

  function evaluateCandidates(candidates, config) {
    if (!Array.isArray(candidates) || candidates.length === 0) {
      return { ranked: [], weightMeta: null, warnings: ['無候選方案可評分'] };
    }

    const criteria = config.criteria || SCENARIO_TEMPLATES.tw_ca_flight.criteria;
    const keys = Object.keys(criteria);
    const weightMeta = normalizeWeights(config.weights, keys);
    const warnings = [];

    const bounds = {};
    for (const k of keys) {
      const vals = candidates
        .map(c => Number(c.metrics?.[k]))
        .filter(v => Number.isFinite(v));

      if (vals.length === 0) {
        bounds[k] = { min: 0, max: 0, valid: false };
        warnings.push(`維度 ${k} 缺乏有效數值`);
      } else {
        bounds[k] = {
          min: Math.min(...vals),
          max: Math.max(...vals),
          valid: true
        };
      }
    }

    const scored = candidates.map((c, index) => {
      const breakdown = {};
      let totalScore = 0;
      const itemWarnings = [];

      for (const k of keys) {
        const rawVal = Number(c.metrics?.[k]);
        const dir = criteria[k].direction === 'min' ? 'min' : 'max';
        const b = bounds[k];
        const w = weightMeta.weights[k];

        let normScore = 0;
        if (!Number.isFinite(rawVal) || !b.valid) {
          itemWarnings.push(`${k} 缺值以 0 分計`);
          normScore = 0;
        } else if (b.max === b.min) {
          normScore = 100;
        } else if (dir === 'min') {
          normScore = ((b.max - rawVal) / (b.max - b.min)) * 100;
        } else {
          normScore = ((rawVal - b.min) / (b.max - b.min)) * 100;
        }

        const weighted = (normScore * w) / 100;
        totalScore += weighted;

        breakdown[k] = {
          raw: Number.isFinite(rawVal) ? rawVal : null,
          normalized: Number(normScore.toFixed(2)),
          weight: w,
          weighted: Number(weighted.toFixed(2))
        };
      }

      return {
        id: c.id || `item_${index + 1}`,
        name: String(c.name || `方案 ${index + 1}`),
        totalScore: Number(totalScore.toFixed(2)),
        breakdown,
        warnings: itemWarnings
      };
    });

    scored.sort((a, b) => {
      if (b.totalScore !== a.totalScore) return b.totalScore - a.totalScore;
      const aR1 = a.breakdown.R1 ? a.breakdown.R1.normalized : 0;
      const bR1 = b.breakdown.R1 ? b.breakdown.R1.normalized : 0;
      return bR1 - aR1;
    });

    const topScore = scored[0].totalScore;
    const ranked = scored.map((item, idx) => ({
      rank: idx + 1,
      deltaFromTop: Number((item.totalScore - topScore).toFixed(2)),
      ...item
    }));

    return { ranked, weightMeta, warnings };
  }

  return {
    SCENARIO_TEMPLATES,
    normalizeWeights,
    extractLaptopImportRows,
    evaluateCandidates
  };
});
