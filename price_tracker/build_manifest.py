import argparse
import base64
import hashlib
import json
from pathlib import Path

TARGET_FILES = [
    "HANDOFF_MASTER.md",
    "PriceTracker_AutoFetch.gs",
    "PriceTracker_BatchRunner.gs",
    "PriceTracker_Setup.gs",
    "PriceTracker_StaleCheck.gs",
    "alert_dispatcher.py",
    "alert_rules.json",
    "build_manifest.py",
    "channel_csv_importer.py",
    "handoff_packager.html",
    "history_tracker.py",
    "index.html",
    "laptop_normalizer.py",
    "laptops_template.csv",
    "local_price_fetcher.py",
    "pilot_card_compiler.py",
    "pilot_dashboard.html",
    "pipeline_orchestrator.py",
    "preset_importer_snippet.html",
    "r1_r5_default_preset.json",
    "run_daily.bat",
    "run_daily_local.py",
    "run_e2e_verify.py",
    "sample_laptops.json",
    "scorer_app.html",
    "scoring_engine.js",
    "setup_windows_scheduler.ps1",
    "test_pipeline.py",
    "test_scoring.js",
]

VERSION_LABEL = "v2.8"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sync_handoff_packager(base_dir: Path, version_label: str = VERSION_LABEL) -> Path:
    """重新產生 handoff_packager.html，將其餘正式檔以 Base64 + SHA-256 內嵌"""
    embedded: dict[str, dict] = {}
    total_bytes = 0
    for rel in sorted(TARGET_FILES):
        if rel == "handoff_packager.html":
            continue
        p = base_dir / rel
        if not p.exists():
            raise FileNotFoundError(f"找不到要內嵌的檔案：{p}")
        raw = p.read_bytes()
        total_bytes += len(raw)
        embedded[rel] = {
            "b64": base64.b64encode(raw).decode("ascii"),
            "bytes": len(raw),
            "expectedSha256": hashlib.sha256(raw).hexdigest(),
        }

    bundle_json = json.dumps(embedded, ensure_ascii=False)
    file_count = len(embedded)

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>筆電 #2 追蹤與通用比價評分器 — {version_label} 最終稽核總交付打包器</title>
  <style>
    body {{ font-family: system-ui, -apple-system, 'Noto Sans TC', sans-serif; max-width: 960px; margin: 24px auto; padding: 0 16px; color: #0f172a; background: #f8fafc; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 18px 20px; margin-bottom: 16px; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }}
    .head {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }}
    h1 {{ font-size: 1.25rem; margin: 0; }}
    .pill {{ display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 700; background: #dcfce7; color: #166534; border: 1px solid #bbf7d0; }}
    .meta {{ margin-top: 8px; font-size: 0.84rem; color: #475569; }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }}
    button {{ padding: 8px 14px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; color: #0f172a; cursor: pointer; font-weight: 600; font-size: 0.86rem; }}
    button.primary {{ background: #4f46e5; color: #fff; border-color: #4f46e5; }}
    button:hover {{ opacity: 0.92; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
    th, td {{ border-bottom: 1px solid #e2e8f0; padding: 9px 10px; text-align: left; }}
    th {{ background: #f8fafc; color: #334155; font-weight: 600; }}
    code {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 0.76rem; word-break: break-all; color: #334155; }}
    .ok {{ color: #15803d; font-weight: 700; }}
    .err {{ color: #b91c1c; font-weight: 700; }}
    .scroll {{ overflow-x: auto; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="head">
      <h1>筆電 #2 追蹤、階段二 3C 先導卡與通用比價評分器（{version_label} 最終稽核總交付包）</h1>
      <span id="verifyPill" class="pill">驗證中…</span>
    </div>
    <div class="meta">內嵌 {file_count} 份正式檔（總計 {total_bytes:,} bytes）｜ 瀏覽器端 Web Crypto 即時 SHA-256 驗證</div>
    <div class="toolbar">
      <button class="primary" id="btnDownloadAll">依序下載全部 {file_count} 份正式檔 + manifest.sha256</button>
      <button id="btnDownloadManifest">僅下載 manifest.sha256</button>
    </div>
  </div>
  <div class="card scroll">
    <table>
      <thead><tr><th>檔名</th><th>大小</th><th>Web Crypto SHA-256</th><th>狀態</th><th>操作</th></tr></thead>
      <tbody id="fileTableBody"></tbody>
    </table>
  </div>
  <script>
    const EMBEDDED_BUNDLE = {bundle_json};
    function b64ToBytes(b64) {{
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return bytes;
    }}
    async function sha256Bytes(bytes) {{
      const hashBuffer = await crypto.subtle.digest('SHA-256', bytes);
      return Array.from(new Uint8Array(hashBuffer)).map(b => b.toString(16).padStart(2, '0')).join('');
    }}
    function triggerDownloadBytes(filename, bytes, mime) {{
      const blob = new Blob([bytes], {{ type: mime || 'application/octet-stream' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }}
    let manifestText = '';
    const decodedFiles = {{}};
    async function init() {{
      const tbody = document.getElementById('fileTableBody');
      const pill = document.getElementById('verifyPill');
      const lines = [];
      let allOk = true;
      for (const [name, info] of Object.entries(EMBEDDED_BUNDLE)) {{
        const bytes = b64ToBytes(info.b64);
        decodedFiles[name] = bytes;
        const actual = await sha256Bytes(bytes);
        const match = actual === info.expectedSha256;
        if (!match) allOk = false;
        lines.push(`${{actual}}  ${{name}}`);
        const tr = document.createElement('tr');
        tr.innerHTML = `<td><strong>${{name}}</strong></td><td>${{info.bytes.toLocaleString()}} B</td><td><code>${{actual}}</code></td><td class="${{match ? 'ok' : 'err'}}">${{match ? 'OK' : 'MISMATCH'}}</td><td><button type="button">下載</button></td>`;
        tr.querySelector('button').addEventListener('click', () => triggerDownloadBytes(name, bytes, 'text/plain;charset=utf-8'));
        tbody.appendChild(tr);
      }}
      manifestText = lines.join('\\n') + '\\n';
      pill.textContent = allOk ? `已驗證 (${{Object.keys(EMBEDDED_BUNDLE).length}}/${{Object.keys(EMBEDDED_BUNDLE).length}} OK)` : '校驗異常';
      if (!allOk) {{ pill.style.background = '#fee2e2'; pill.style.color = '#991b1b'; }}
    }}
    document.getElementById('btnDownloadManifest').addEventListener('click', () => {{
      triggerDownloadBytes('manifest.sha256', new TextEncoder().encode(manifestText), 'text/plain;charset=utf-8');
    }});
    document.getElementById('btnDownloadAll').addEventListener('click', async () => {{
      for (const [name, bytes] of Object.entries(decodedFiles)) {{
        triggerDownloadBytes(name, bytes, 'text/plain;charset=utf-8');
        await new Promise(r => setTimeout(r, 180));
      }}
      triggerDownloadBytes('manifest.sha256', new TextEncoder().encode(manifestText), 'text/plain;charset=utf-8');
    }});
    init();
  </script>
</body>
</html>
"""
    out_path = base_dir / "handoff_packager.html"
    out_path.write_text(html_doc, encoding="utf-8")
    print(f"已同步更新 {out_path}（內嵌 {file_count} 檔，{total_bytes:,} bytes）")
    return out_path


def generate_manifest(base_dir: Path) -> None:
    lines = []
    missing = []
    for rel in sorted(TARGET_FILES):
        p = base_dir / rel
        if not p.exists():
            missing.append(rel)
            continue
        lines.append(f"{sha256_file(p)}  {rel}")

    if missing:
        print(f"警告：找不到以下檔案 -> {missing}")

    manifest_path = base_dir / "manifest.sha256"
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已產出 {manifest_path}（共 {len(lines)} 筆校驗碼）")


def verify_manifest(base_dir: Path) -> int:
    manifest_path = base_dir / "manifest.sha256"
    if not manifest_path.exists():
        print("錯誤：找不到 manifest.sha256")
        return 1

    ok_cnt = 0
    fail_cnt = 0
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected_hash, rel = line.split("  ", 1)
        p = base_dir / rel
        if not p.exists():
            print(f"[MISSING] {rel}")
            fail_cnt += 1
            continue
        actual = sha256_file(p)
        if actual == expected_hash:
            print(f"[OK]      {rel}")
            ok_cnt += 1
        else:
            print(f"[MISMATCH]{rel} (expected {expected_hash[:12]}..., got {actual[:12]}...)")
            fail_cnt += 1

    print(f"驗證結果：通過 {ok_cnt} 筆，失敗 {fail_cnt} 筆")
    return 0 if fail_cnt == 0 else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="交付包 SHA-256 清單與打包器同步工具 (v2.8)")
    parser.add_argument("--verify", action="store_true", help="驗證現有 manifest.sha256")
    parser.add_argument("--sync-packager", action="store_true", help="重新同步 handoff_packager.html 內嵌檔後再產出 manifest.sha256")
    parser.add_argument("-d", "--dir", type=Path, default=Path("."))
    args = parser.parse_args()
    if args.verify:
        raise SystemExit(verify_manifest(args.dir))
    if args.sync_packager:
        sync_handoff_packager(args.dir)
    generate_manifest(args.dir)
