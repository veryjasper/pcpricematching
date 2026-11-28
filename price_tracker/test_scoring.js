'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const BASE_DIR = __dirname;
const ScoringEngine = require(path.join(BASE_DIR, 'scoring_engine.js'));

let passed = 0;
let failed = 0;

function runTest(name, fn) {
  try {
    fn();
    console.log(`[PASS] ${name}`);
    passed += 1;
  } catch (err) {
    console.error(`[FAIL] ${name}: ${err.message}`);
    failed += 1;
  }
}

runTest('normalizeWeights: 預設台加機票權重總和嚴格為 100 且不觸發縮放', () => {
  const preset = JSON.parse(fs.readFileSync(path.join(BASE_DIR, 'r1_r5_default_preset.json'), 'utf8'));
  const res = ScoringEngine.normalizeWeights(preset.weights);
  const sum = Number(Object.values(res.weights).reduce((a, b) => a + b, 0).toFixed(10));
  assert.strictEqual(sum, 100);
  assert.strictEqual(res.wasNormalized, false);
  assert.strictEqual(res.rawTotal, 100);
});

runTest('normalizeWeights: 循環小數與任意比例尾項吸收誤差，總和嚴格等於 100', () => {
  const testVectors = [
    { R1: 1, R2: 1, R3: 1, R4: 0, R5: 0 },
    { R1: 1, R2: 1, R3: 1, R4: 1, R5: 1 },
    { R1: 7, R2: 11, R3: 13, R4: 17, R5: 19 },
    { R1: 33.333, R2: 33.333, R3: 33.333, R4: 0, R5: 0 },
    { R1: 0.1, R2: 0.2, R3: 0.3, R4: 0.4, R5: 0.7 }
  ];
  for (const vec of testVectors) {
    const res = ScoringEngine.normalizeWeights(vec);
    const sum = Number(Object.values(res.weights).reduce((a, b) => a + b, 0).toFixed(10));
    assert.strictEqual(sum, 100, `Expected sum 100 for ${JSON.stringify(vec)}, got ${sum}`);
  }
});

runTest('normalizeWeights: 負數、NaN 或總和為 0 必須拋出錯誤', () => {
  assert.throws(() => ScoringEngine.normalizeWeights(null), /缺少 weights/);
  assert.throws(() => ScoringEngine.normalizeWeights({ R1: -1, R2: 50, R3: 20, R4: 20, R5: 11 }), /數值無效/);
  assert.throws(() => ScoringEngine.normalizeWeights({ R1: 0, R2: 0, R3: 0, R4: 0, R5: 0 }), /不可為 0/);
  assert.throws(() => ScoringEngine.normalizeWeights({ R1: 'abc', R2: 20, R3: 20, R4: 20, R5: 20 }), /數值無效/);
});

runTest('evaluateCandidates: 台加機票情境排序與榜首差計算正確', () => {
  const candidates = [
    { id: 'A', name: '直飛高價', metrics: { R1: 42000, R2: 11.5, R3: 8, R4: 0, R5: 9 } },
    { id: 'B', name: '轉機平價', metrics: { R1: 31000, R2: 17.0, R3: 9, R4: 1, R5: 7 } }
  ];
  const out = ScoringEngine.evaluateCandidates(candidates, ScoringEngine.SCENARIO_TEMPLATES.tw_ca_flight);
  assert.strictEqual(out.ranked.length, 2);
  assert.strictEqual(out.ranked[0].rank, 1);
  assert.strictEqual(out.ranked[0].deltaFromTop, 0);
  assert.ok(out.ranked[1].deltaFromTop <= 0);
});

runTest('evaluateCandidates: 同分時以 R1 正規化分數高者決勝', () => {
  const candidates = [
    { id: 'c1', name: '低價但慢', metrics: { R1: 100, R2: 200 } },
    { id: 'c2', name: '高價但快', metrics: { R1: 200, R2: 100 } }
  ];
  const config = {
    criteria: {
      R1: { label: '價格', direction: 'min' },
      R2: { label: '時間', direction: 'min' }
    },
    weights: { R1: 50, R2: 50 }
  };
  const out = ScoringEngine.evaluateCandidates(candidates, config);
  assert.strictEqual(out.ranked[0].id, 'c1');
  assert.strictEqual(out.ranked[0].totalScore, 50);
  assert.strictEqual(out.ranked[1].totalScore, 50);
});

runTest('evaluateCandidates: 筆電情境僅納入白名單合規 ACTIVE 項目', () => {
  const laptops = JSON.parse(fs.readFileSync(path.join(BASE_DIR, 'sample_laptops.json'), 'utf8'));
  const VALID_MODELS = new Set(['16IMH10', '16AKP10', 'ThinkBook16G8', 'OmniBook3_16']);
  const eligible = laptops.filter(item =>
    VALID_MODELS.has(item.model_code) &&
    !item.is_custom_upgrade &&
    item.tax_included !== false &&
    item.status === 'ACTIVE' &&
    item.can_compile_card !== false &&
    item.net_price > 0
  );
  assert.strictEqual(eligible.length, 2);
  const out = ScoringEngine.evaluateCandidates(
    eligible.map((item, idx) => ({
      id: `lap_${idx + 1}`,
      name: item.model_code,
      metrics: {
        R1: item.net_price,
        R2: item.ram_gb,
        R3: Number(item.ssd_tb),
        R4: item.warranty_months,
        R5: 8.5
      }
    })),
    ScoringEngine.SCENARIO_TEMPLATES.laptop_compare
  );
  assert.strictEqual(out.ranked[0].name, '16IMH10');
  assert.strictEqual(out.ranked[0].totalScore, 80);
  assert.strictEqual(out.ranked[1].name, '16AKP10');
  assert.strictEqual(out.ranked[1].totalScore, 60);
});

runTest('extractLaptopImportRows: 同時相容 dashboard_bundle.json、pilot_cards.json 與純陣列', () => {
  const bundleObj = {
    cards: [{ model_code: '16IMH10', net_price: 28900, ram_gb: 16, ssd_tb: '1', warranty_months: 24 }],
    blocked: [{ model_code: 'ThinkBook16G8', block_reasons: ['CUSTOM_UPGRADE_EXCLUDED'] }]
  };
  const rows = ScoringEngine.extractLaptopImportRows(bundleObj);
  assert.strictEqual(rows.length, 2);
  assert.strictEqual(rows[0].status, 'ACTIVE');
  assert.strictEqual(rows[0].can_compile_card, true);
  assert.strictEqual(rows[1].is_custom_upgrade, true);
  assert.strictEqual(rows[1].can_compile_card, false);
  assert.strictEqual(ScoringEngine.extractLaptopImportRows([{ model_code: '16AKP10' }]).length, 1);
  assert.throws(() => ScoringEngine.extractLaptopImportRows({ foo: 'bar' }), /必須為陣列/);
});

runTest('scorer_app.html: 內嵌 ScoringEngine 與 scoring_engine.js 結果一致', () => {
  const htmlPath = path.join(BASE_DIR, 'scorer_app.html');
  assert.ok(fs.existsSync(htmlPath), '找不到 scorer_app.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
  assert.ok(scripts.length >= 2, 'scorer_app.html 缺少內嵌腳本');

  const sandbox = { self: {} };
  sandbox.window = sandbox.self;
  vm.runInNewContext(scripts[0], sandbox);
  const embedded = sandbox.self.ScoringEngine;
  assert.ok(embedded && typeof embedded.normalizeWeights === 'function');
  assert.ok(typeof embedded.extractLaptopImportRows === 'function');

  const a = ScoringEngine.normalizeWeights({ R1: 7, R2: 11, R3: 13, R4: 17, R5: 19 });
  const b = embedded.normalizeWeights({ R1: 7, R2: 11, R3: 13, R4: 17, R5: 19 });
  assert.strictEqual(JSON.stringify(a), JSON.stringify(b));
});

console.log(`\n測試完成：通過 ${passed} 項，失敗 ${failed} 項`);
process.exit(failed === 0 ? 0 : 1);
