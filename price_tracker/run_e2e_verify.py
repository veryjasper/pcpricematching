import argparse
import base64
import hashlib
import json
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def run_step(title: str, cmd: list[str], cwd: Path) -> None:
    print(f"\n=== [STEP] {title} ===")
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.stderr.strip():
        print(proc.stderr.strip())
    if proc.returncode != 0:
        raise RuntimeError(f"步驟失敗：{title} (exit={proc.returncode})")
    print(f"[OK] {title}")


def verify_static_integrity(base_dir: Path) -> None:
    print("\n=== [STEP] Step 0: 全檔靜態語法、JSON 合法性與內嵌打包器一致性檢查 ===")
    py_files = sorted(base_dir.glob("*.py"))
    for p in py_files:
        py_compile.compile(str(p), doraise=True)
    print(f"[OK] Python 語法編譯檢查：{len(py_files)} 檔全數通過")

    json_files = sorted(base_dir.glob("*.json"))
    for j in json_files:
        json.loads(j.read_text(encoding="utf-8"))
    print(f"[OK] JSON 格式解析檢查：{len(json_files)} 檔全數通過")

    # Verify handoff_packager.html embedded Base64 payload matches on-disk files byte-for-byte
    pkg_path = base_dir / "handoff_packager.html"
    if pkg_path.exists():
        html_text = pkg_path.read_text(encoding="utf-8")
        m = re.search(r"const EMBEDDED_BUNDLE = (\{[\s\S]*?\});\s*\n\s*function b64ToBytes", html_text)
        if not m:
            raise RuntimeError("handoff_packager.html 找不到 EMBEDDED_BUNDLE 區塊")
        bundle = json.loads(m.group(1))
        for fname, info in bundle.items():
            disk_bytes = (base_dir / fname).read_bytes()
            dec_bytes = base64.b64decode(info["b64"])
            if disk_bytes != dec_bytes:
                raise RuntimeError(f"handoff_packager.html 內嵌檔案與磁碟不一致：{fname}")
            if hashlib.sha256(dec_bytes).hexdigest() != info["expectedSha256"]:
                raise RuntimeError(f"handoff_packager.html 內嵌 SHA-256 不符：{fname}")
        print(f"[OK] handoff_packager.html 內嵌一致性：{len(bundle)} 檔位元組 100% 吻合")


def verify_apps_script_with_node(base_dir: Path) -> None:
    node = shutil.which("node") or shutil.which("nodejs")
    if not node:
        raise RuntimeError("找不到 Node.js，無法驗證 Apps Script 與評分引擎")

    js_probe = r"""
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');

const dir = process.argv[1];
const gsFiles = [
  'PriceTracker_AutoFetch.gs',
  'PriceTracker_StaleCheck.gs',
  'PriceTracker_BatchRunner.gs',
  'PriceTracker_Setup.gs'
];

for (const f of gsFiles) {
  const code = fs.readFileSync(path.join(dir, f), 'utf8');
  new vm.Script(code, { filename: f });
}

let fetchCalls = 0;
const logRows = [];
const mockLogSheet = {
  getRange: () => ({ setValues: () => ({ setFontWeight: () => ({ setBackground: () => {} }) }) }),
  setFrozenRows: () => {},
  appendRow: (r) => logRows.push(r)
};
const trackRows = [[
  '16IMH10_83JM001KTW_U5-225H_16G_1T_100sRGB_PChome', 'PChome',
  'https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10', 29900, 500, 400,
  29000, 'ACTIVE', 0, true, '', ''
], [
  'OmniBook3_16_B73Z6PA_R5-AI340_16G_0.5T_45NTSC_CoolPC_CUSTOM', 'CoolPC',
  'https://www.coolpc.com.tw/example-omnibook3', 23900, 0, 0,
  23900, 'STALE_LINK', 3, false, 'DOM_STALE_MATCH', ''
]];
const mockTrackSheet = {
  getLastRow: () => 3,
  getRange: (r, c, nr, nc) => {
    if (nc === 12) {
      return { getValues: () => trackRows.map(x => [...x]), setValues: () => {} };
    }
    return { setBackground: () => {}, setDataValidation: () => {} };
  }
};
const sheets = { Laptop_Price_Track: mockTrackSheet };

const sandbox = {
  console,
  Utilities: {
    sleep: () => {},
    formatDate: () => '2026-11-28 09:00:00'
  },
  UrlFetchApp: {
    fetch: (url) => {
      fetchCalls += 1;
      if (url.includes('ecapi.pchome.com.tw') && fetchCalls === 1) {
        return { getResponseCode: () => 503, getContentText: () => 'Service Unavailable' };
      }
      if (url.includes('ecapi.pchome.com.tw')) {
        return {
          getResponseCode: () => 200,
          getContentText: () => JSON.stringify({
            'EXAMPLE-16IMH10': { Name: 'IdeaPad 16IMH10', Price: { P: 29900 } }
          })
        };
      }
      return {
        getResponseCode: () => 200,
        getContentText: () => '<html><title>16IMH10</title><button>加入購物車</button></html>'
      };
    }
  },
  SpreadsheetApp: {
    getActiveSpreadsheet: () => ({
      getSheetByName: (name) => sheets[name] || null,
      insertSheet: (name) => { sheets[name] = mockLogSheet; return mockLogSheet; }
    })
  },
  Session: { getActiveUser: () => ({ getEmail: () => '' }) },
  MailApp: { sendEmail: () => {} }
};

for (const f of gsFiles) {
  vm.runInNewContext(fs.readFileSync(path.join(dir, f), 'utf8'), sandbox, { filename: f });
}

sandbox.runDailyPriceCheck();
assert.ok(fetchCalls >= 2, 'Expected exponential backoff retry on HTTP 503');
assert.strictEqual(logRows.length, 1, 'Expected 1 Execution_Log row appended');
assert.strictEqual(logRows[0][8], 1, 'Expected Total_Retries === 1');

const exported = JSON.parse(sandbox.exportTrackSheetToJson());
assert.strictEqual(exported.length, 2);
assert.strictEqual(exported[0].model_code, '16IMH10');
assert.strictEqual(exported[1].model_code, 'OmniBook3_16');
assert.strictEqual(exported[1].is_custom_upgrade, true);
const anomalyRes = sandbox.evaluateListingStatus({
  url: 'https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10',
  channel: 'PChome',
  prevOosStreak: 0,
  listPrice: 999,
  instantDiscount: 0,
  verifiedCoupon: 0
});
assert.strictEqual(anomalyRes.canCompileCard, false, 'Expected GAS to block NT$ 999 anomaly price');
assert.strictEqual(anomalyRes.reason, 'PRICE_OUT_OF_SANE_RANGE');
console.log('Apps Script syntax + backoff + Execution_Log + Setup export + anomaly guard mock test: PASS');
"""
    run_step("Step 4: Apps Script 4 檔語法與退避重試／Execution_Log／Setup 匯出模擬驗證", [node, "-e", js_probe, str(base_dir)], base_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="v2.8 端到端全鏈路驗證腳本")
    parser.add_argument("--skip-manifest", action="store_true", help="略過 manifest.sha256 校驗")
    args = parser.parse_args()

    node = shutil.which("node") or shutil.which("nodejs")
    if not node:
        raise SystemExit("錯誤：環境缺少 Node.js")

    verify_static_integrity(BASE_DIR)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        ops_dir = tmp_dir / "dist_ops"

        run_step(
            "Step 1: pipeline_orchestrator.py 單鍵全流程編排",
            [sys.executable, str(BASE_DIR / "pipeline_orchestrator.py"), "-i", str(BASE_DIR / "sample_laptops.json"), "-o", str(ops_dir)],
            BASE_DIR,
        )

        bundle = json.loads((ops_dir / "dashboard_bundle.json").read_text(encoding="utf-8"))
        if bundle["summary"]["compiled_count"] != 2 or bundle["summary"]["blocked_count"] != 2:
            raise RuntimeError(f"先導卡放行/阻擋筆數異常：{bundle['summary']}")
        print("[OK] 先導卡編譯數量核對：放行 2 張、阻擋 2 筆")

        run_step("Step 2: Python 管線與編排測試套件 (test_pipeline.py)", [sys.executable, str(BASE_DIR / "test_pipeline.py")], BASE_DIR)
        run_step("Step 3: JS 評分引擎與前端整合測試 (test_scoring.js)", [node, str(BASE_DIR / "test_scoring.js")], BASE_DIR)
        verify_apps_script_with_node(BASE_DIR)

        if not args.skip_manifest:
            run_step("Step 5: SHA-256 清單完整性驗證 (build_manifest.py --verify)", [sys.executable, str(BASE_DIR / "build_manifest.py"), "--verify", "-d", str(BASE_DIR)], BASE_DIR)

    print("\n=========================================")
    print("ALL v2.8 E2E VERIFICATION CHECKS PASSED")
    print("=========================================")


if __name__ == "__main__":
    main()
