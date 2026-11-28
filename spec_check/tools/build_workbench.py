#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_workbench.py — 雙階段互動式複核工作台產生器（v22 強化版）
- 零外部套件（Python 3 標準庫）
- 自動從階段一（26 列）與階段二（18 列）複核卡萃取全部 44 列條目與原頁 URL
- v22 新增功能：
  * file:// 離線環境安全的剪貼簿複製備援（execCommand fallback）
  * 狀態篩選（全部 / 未標記 / ✔ 一致 / ✗ 有變動 / ✕ 打不開）與即時關鍵字搜尋
  * 自訂截圖日期選擇器（預設今日，支援補記 Day 1 / Day 2 檔名）
  * 單鍵匯出 / 匯入 JSON 進度備份（跨裝置不遺失）
  * 即時達標案數預覽（顯示目前已勾選 ✔ 滿 ≥2 條之案例數）
- 支援 --self-test。
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import samename_build_v02 as sb

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


def clean_src_token(label: str) -> str:
    s = re.sub(r"[\s/\\:*?\"<>|_]+", "", label or "Source")
    return s[:16] or "Source"


def extract_items(card_path: Path, phase_key: str, phase_label: str) -> list:
    cases = sb.parse_card(card_path.read_text(encoding="utf-8"))
    items = []
    for c in cases:
        for r in c["rows"]:
            m = MD_LINK_RE.search(r["source"])
            src_label = m.group(1) if m else r["source"]
            url = m.group(2) if m else ""
            items.append({
                "phase": phase_key,
                "phase_label": phase_label,
                "id": r["id"],
                "case": c["title"],
                "zone": r["zone"],
                "source_label": src_label,
                "source_token": clean_src_token(src_label),
                "url": url,
                "field": r["field"],
                "claim": r["claim"],
                "value": r["value"],
                "v1": r["v1"],
                "v2": r["v2"],
            })
    return items


def render_workbench_html(items: list) -> str:
    p1_cnt = sum(1 for x in items if x["phase"] == "p1")
    p2_cnt = sum(1 for x in items if x["phase"] == "p2")
    data_json = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex,nofollow">
<title>電腦規格查證紀錄｜雙階段互動式複核工作台（{len(items)} 列 v22 強化版）</title>
<style>
  :root {{ --bg:#f6f7f9; --card:#fff; --ink:#1f2937; --muted:#6b7280; --accent:#2563eb; --ok:#15803d; --warn:#b45309; --err:#b91c1c; --border:#e5e7eb; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans TC",sans-serif; background:var(--bg); color:var(--ink); line-height:1.55; padding:20px 16px 64px; }}
  .wrap {{ max-width:1080px; margin:0 auto; }}
  h1 {{ margin:0 0 6px; font-size:1.45rem; }}
  .sub {{ color:var(--muted); margin:0 0 14px; font-size:0.92rem; }}
  .toolbar {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px; }}
  .tab, .pill {{ border:1px solid var(--border); background:#fff; padding:6px 13px; border-radius:999px; cursor:pointer; font-size:0.84rem; font-weight:600; }}
  .tab.active, .pill.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
  .search-in, .date-in {{ border:1px solid var(--border); border-radius:8px; padding:6px 10px; font-size:0.85rem; background:#fff; }}
  .search-in {{ min-width:200px; flex:1; }}
  .report-box {{ background:#111827; color:#f9fafb; border-radius:12px; padding:14px 16px; margin-bottom:18px; position:sticky; top:8px; z-index:10; box-shadow:0 8px 24px rgba(0,0,0,.15); }}
  .report-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; margin-bottom:8px; }}
  .gate-pill {{ display:inline-block; background:#1f2937; color:#93c5fd; padding:3px 9px; border-radius:999px; font-size:0.8rem; margin-left:6px; }}
  #reportText {{ font-family:ui-monospace,Consolas,monospace; font-size:0.84rem; background:#1f2937; padding:9px 12px; border-radius:8px; word-break:break-all; min-height:34px; }}
  .btn {{ border:none; border-radius:8px; padding:6px 11px; font-size:0.83rem; cursor:pointer; font-weight:600; }}
  .btn-primary {{ background:var(--accent); color:#fff; }}
  .btn-muted {{ background:#374151; color:#e5e7eb; }}
  .btn-copy {{ background:#e5e7eb; color:#111827; }}
  .case-head {{ margin:20px 0 8px; font-size:1.02rem; font-weight:700; border-left:4px solid var(--accent); padding-left:10px; display:flex; justify-content:space-between; align-items:center; }}
  .case-stat {{ font-size:0.8rem; font-weight:600; color:var(--muted); }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:13px 15px; margin-bottom:10px; }}
  .card-top {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:0.78rem; font-weight:700; background:#eff6ff; color:var(--accent); }}
  .meta {{ font-size:0.86rem; color:var(--muted); margin:3px 0; }}
  .obs {{ font-size:0.86rem; background:#f9fafb; border-left:3px solid #d1d5db; padding:7px 10px; border-radius:4px; margin:7px 0; }}
  .actions {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:8px; }}
  .actions a {{ text-decoration:none; background:var(--accent); color:#fff; padding:6px 11px; border-radius:8px; font-size:0.83rem; font-weight:600; }}
  .radio-group {{ display:inline-flex; gap:4px; margin-left:auto; flex-wrap:wrap; align-items:center; }}
  .radio-group button {{ border:1px solid var(--border); background:#fff; padding:5px 9px; border-radius:7px; cursor:pointer; font-size:0.82rem; }}
  .radio-group button.active-ok {{ background:#dcfce7; border-color:#15803d; color:#15803d; font-weight:700; }}
  .radio-group button.active-diff {{ background:#fef3c7; border-color:#b45309; color:#b45309; font-weight:700; }}
  .radio-group button.active-fail {{ background:#fee2e2; border-color:#b91c1c; color:#b91c1c; font-weight:700; }}
  .note-in {{ border:1px solid var(--border); border-radius:7px; padding:5px 8px; font-size:0.82rem; width:180px; }}
  .toast {{ position:fixed; bottom:18px; right:18px; background:#111827; color:#fff; padding:8px 14px; border-radius:8px; font-size:0.85rem; opacity:0; pointer-events:none; transition:opacity .2s; z-index:99; }}
  .toast.show {{ opacity:1; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>電腦規格查證紀錄｜雙階段互動式複核工作台（{len(items)} 列 v22 強化版）</h1>
  <p class="sub">資料自動由階段一（{p1_cnt} 列）與階段二（{p2_cnt} 列）複核卡生成，支援離線剪貼簿、篩選搜尋、自訂截圖日期與 JSON 進度備份。</p>
  <div class="toolbar">
    <button class="tab active" id="tab-p1" onclick="setTab('p1')">階段一：筆電與桌機（{p1_cnt} 列）</button>
    <button class="tab" id="tab-p2" onclick="setTab('p2')">階段二：3C 六大品類（{p2_cnt} 列）</button>
    <button class="tab" id="tab-all" onclick="setTab('all')">全部檢視（{len(items)} 列）</button>
    <label style="margin-left:auto;font-size:0.84rem;color:var(--muted);">截圖日期：
      <input type="date" id="datePicker" class="date-in" onchange="render()">
    </label>
  </div>
  <div class="toolbar">
    <button class="pill active" id="flt-all" onclick="setFilter('all')">全部狀態</button>
    <button class="pill" id="flt-todo" onclick="setFilter('todo')">未標記</button>
    <button class="pill" id="flt-ok" onclick="setFilter('✔')">✔ 一致</button>
    <button class="pill" id="flt-diff" onclick="setFilter('✗')">✗ 有變動</button>
    <button class="pill" id="flt-fail" onclick="setFilter('✕')">✕ 打不開</button>
    <input type="search" id="searchBox" class="search-in" placeholder="搜尋編號、機型、來源或欄位..." oninput="render()">
  </div>
  <div class="report-box">
    <div class="report-head">
      <div>
        <strong>即時給 Claude 的一行回報（已標記 <span id="doneCount">0</span> / <span id="tabTotal">{p1_cnt}</span>）</strong>
        <span class="gate-pill" id="gatePreview">達標案例預覽：0 案</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;">
        <button class="btn btn-primary" onclick="copyReport()">複製這行貼給 Claude</button>
        <button class="btn btn-muted" onclick="exportProgress()">匯出備份 JSON</button>
        <button class="btn btn-muted" onclick="document.getElementById('importFile').click()">匯入備份</button>
        <input type="file" id="importFile" accept=".json" style="display:none" onchange="importProgress(event)">
        <button class="btn btn-muted" onclick="resetAll()">清除暫存</button>
      </div>
    </div>
    <div id="reportText">（點選下方每條的 ✔ / ✗ / ✕ 後會自動組合）</div>
  </div>
  <div id="list"></div>
</div>
<div class="toast" id="toast"></div>
<script>
const STORAGE_KEY = 'pc_spec_workbench_v20';
const ITEMS = {data_json};
let curTab = 'p1';
let curFilter = 'all';
let state = {{}};
try {{ state = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{{}}'); }} catch (e) {{ state = {{}}; }}

function initDatePicker() {{
  const d = new Date();
  const p = n => String(n).padStart(2,'0');
  document.getElementById('datePicker').value = `${{d.getFullYear()}}-${{p(d.getMonth()+1)}}-${{p(d.getDate())}}`;
}}
function selectedDateToken() {{
  const v = document.getElementById('datePicker').value;
  if (v) return v.replace(/-/g, '');
  const d = new Date();
  const p = n => String(n).padStart(2,'0');
  return d.getFullYear() + p(d.getMonth()+1) + p(d.getDate());
}}
function showToast(msg) {{
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 1600);
}}
function copySafe(txt) {{
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    return navigator.clipboard.writeText(txt).catch(() => fallbackCopy(txt));
  }}
  return Promise.resolve(fallbackCopy(txt));
}}
function fallbackCopy(txt) {{
  const ta = document.createElement('textarea');
  ta.value = txt;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  try {{ document.execCommand('copy'); }} catch (e) {{}}
  document.body.removeChild(ta);
}}
function saveState() {{
  try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }} catch (e) {{}}
}}
function esc(s) {{
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}
function setTab(t) {{
  curTab = t;
  ['p1','p2','all'].forEach(k => document.getElementById('tab-'+k).classList.toggle('active', k === t));
  render();
}}
function setFilter(f) {{
  curFilter = f;
  const map = {{ 'all':'flt-all', 'todo':'flt-todo', '✔':'flt-ok', '✗':'flt-diff', '✕':'flt-fail' }};
  Object.entries(map).forEach(([k, id]) => document.getElementById(id).classList.toggle('active', k === f));
  render();
}}
function setMark(id, mark) {{
  state[id] = state[id] || {{ mark:'', note:'' }};
  state[id].mark = (state[id].mark === mark) ? '' : mark;
  saveState();
  render();
}}
function setNote(id, val) {{
  state[id] = state[id] || {{ mark:'', note:'' }};
  state[id].note = val;
  saveState();
  updateReport();
}}
function resetAll() {{
  if (!confirm('確定要清除本機瀏覽器中所有複核標記嗎？')) return;
  state = {{}};
  saveState();
  render();
}}
function exportProgress() {{
  const blob = new Blob([JSON.stringify({{ exported_at: new Date().toISOString(), storage_key: STORAGE_KEY, state }}, null, 2)], {{ type:'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `workbench_progress_${{selectedDateToken()}}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
  showToast('已匯出進度備份 JSON');
}}
function importProgress(ev) {{
  const file = ev.target.files && ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {{
    try {{
      const parsed = JSON.parse(reader.result);
      state = parsed.state || parsed || {{}};
      saveState();
      render();
      showToast('已匯入備份進度');
    }} catch (e) {{
      alert('備份檔格式無效，無法匯入。');
    }}
  }};
  reader.readAsText(file);
  ev.target.value = '';
}}
function tabItems() {{
  return curTab === 'all' ? ITEMS : ITEMS.filter(x => x.phase === curTab);
}}
function visibleItems() {{
  const q = (document.getElementById('searchBox').value || '').trim().toLowerCase();
  return tabItems().filter(it => {{
    const st = state[it.id] || {{ mark:'', note:'' }};
    if (curFilter === 'todo' && st.mark) return false;
    if ((curFilter === '✔' || curFilter === '✗' || curFilter === '✕') && st.mark !== curFilter) return false;
    if (q) {{
      const hay = `${{it.id}} ${{it.case}} ${{it.source_label}} ${{it.field}} ${{it.claim}} ${{it.value}}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});
}}
function updateReport() {{
  const allInTab = tabItems();
  const parts = [];
  const okPerCase = {{}};
  for (const it of allInTab) {{
    const st = state[it.id];
    if (st && st.mark) {{
      parts.push(st.note ? `${{it.id}} ${{st.mark}} ${{st.note}}` : `${{it.id}} ${{st.mark}}`);
      if (st.mark === '✔') okPerCase[it.case] = (okPerCase[it.case] || 0) + 1;
    }}
  }}
  const qualified = Object.values(okPerCase).filter(n => n >= 2).length;
  const totalCases = new Set(allInTab.map(x => x.case)).size;
  document.getElementById('doneCount').textContent = parts.length;
  document.getElementById('tabTotal').textContent = allInTab.length;
  document.getElementById('gatePreview').textContent = `✔ 滿 ≥2 條案例：${{qualified}} / ${{totalCases}} 案`;
  document.getElementById('reportText').textContent = parts.length ? parts.join('、') : '（點選下方每條的 ✔ / ✗ / ✕ 後會自動組合）';
}}
function copyText(txt, btn) {{
  copySafe(txt).then(() => {{
    const old = btn.textContent;
    btn.textContent = '已複製！';
    setTimeout(() => btn.textContent = old, 1100);
  }});
}}
function copyReport() {{
  copySafe(document.getElementById('reportText').textContent).then(() => {{
    showToast('已複製回報文字，可直接貼給 Claude！');
  }});
}}
function render() {{
  const vis = visibleItems();
  const dt = selectedDateToken();
  const cases = [...new Set(vis.map(x => x.case))];
  if (!cases.length) {{
    document.getElementById('list').innerHTML = '<div class="card">（目前篩選或搜尋條件下無符合條目）</div>';
    updateReport();
    return;
  }}
  document.getElementById('list').innerHTML = cases.map(cname => {{
    const caseRows = vis.filter(x => x.case === cname);
    const doneInCase = caseRows.filter(it => state[it.id] && state[it.id].mark).length;
    const rows = caseRows.map(it => {{
      const fname = `${{it.id}}_${{it.source_token}}_${{dt}}.png`;
      const st = state[it.id] || {{ mark:'', note:'' }};
      return `<div class="card">
        <div class="card-top">
          <div><span class="badge">${{esc(it.id)}}</span> <strong>區${{esc(it.zone)}}｜${{esc(it.source_label)}}</strong></div>
          <span class="meta">卡面紀錄：第1次 ${{esc(it.v1 || '—')}} ／ 第2次 ${{esc(it.v2 || '—')}}</span>
        </div>
        <div class="meta"><strong>檢查欄位：</strong>${{esc(it.field)}}｜${{esc(it.claim)}}</div>
        <div class="obs"><strong>目前記的值：</strong>${{esc(it.value)}}</div>
        <div class="actions">
          <a href="${{esc(it.url)}}" target="_blank" rel="noopener">開啟原頁 ↗</a>
          <button class="btn btn-copy" onclick="copyText('${{esc(fname)}}', this)">複製檔名：${{esc(fname)}}</button>
          <div class="radio-group">
            <button class="${{st.mark==='✔'?'active-ok':''}}" onclick="setMark('${{esc(it.id)}}','✔')">✔ 一致</button>
            <button class="${{st.mark==='✗'?'active-diff':''}}" onclick="setMark('${{esc(it.id)}}','✗')">✗ 有變動</button>
            <button class="${{st.mark==='✕'?'active-fail':''}}" onclick="setMark('${{esc(it.id)}}','✕')">✕ 打不開</button>
            <input class="note-in" placeholder="備註（選填）" value="${{esc(st.note)}}" oninput="setNote('${{esc(it.id)}}', this.value)">
          </div>
        </div>
      </div>`;
    }}).join('');
    return `<div class="case-head"><span>${{esc(cname)}}</span><span class="case-stat">已標記 ${{doneInCase}} / ${{caseRows.length}}</span></div>` + rows;
  }}).join('');
  updateReport();
}}
initDatePicker();
render();
</script>
</body>
</html>
"""


def run_self_test():
    c1 = SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"
    c2 = SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"
    items = extract_items(c1, "p1", "階段一") + extract_items(c2, "p2", "階段二")
    assert len(items) == 44, f"Expected 44 items (26+18), got {len(items)}"
    html_out = render_workbench_html(items)
    for token in ("localStorage", "P2-6c", "4d", "fallbackCopy", "exportProgress", "importProgress", "datePicker", "gatePreview"):
        assert token in html_out, f"Missing workbench v22 feature token: {token}"
    print("BUILD_WORKBENCH_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="由階段一與階段二複核卡產出雙階段互動複核工作台（v22）")
    ap.add_argument("--card-p1", default=str(SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"))
    ap.add_argument("--card-p2", default=str(SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"))
    ap.add_argument("-o", "--output", default=str(ROOT_DIR / "07_互動式複核工作台_階段一26列與階段二18列完整版.html"))
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        run_self_test()
        return
    items = extract_items(Path(args.card_p1), "p1", "階段一") + extract_items(Path(args.card_p2), "p2", "階段二")
    Path(args.output).write_text(render_workbench_html(items), encoding="utf-8")
    print(f"OK: generated workbench ({len(items)} items) -> {args.output}")


if __name__ == "__main__":
    main()
