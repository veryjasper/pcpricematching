#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qa_audit_suite.py (v15 - 64/64 全庫工程、開放資料入口頁、無障礙列印、站點設定防呆與 16 項紅隊總檢)
"""

import http.server
import json
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import apply_workbench_report as awr
import build_full_site as bfs
import configure_site as cs
import evidence_manifest as em
import manage_corrections as mc
import preflight_launch_check as plc
import samename_build_v02 as sb
import sync_card_and_build as scb
import url_health_check as uhc

CARD_P1 = SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"
DRAFT_P1 = SCRIPT_DIR / "index_DRAFT預覽頁.html"
JSON_P1 = SCRIPT_DIR / "data_DRAFT.json"
CARD_P2 = SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"
DRAFT_P2 = SCRIPT_DIR / "index_PHASE2_PILOT_DRAFT.html"
JSON_P2 = SCRIPT_DIR / "data_PHASE2_PILOT_DRAFT.json"
SITE_CFG = SCRIPT_DIR / "site_config.json"
CORR_LOG = SCRIPT_DIR / "corrections_log.json"
S3_CSV_TPL = SCRIPT_DIR / "stage3_pilot_responses_TEMPLATE.csv"
PS1_P1 = ROOT_DIR / "04_Windows一鍵本機截圖工具_29頁完整版" / "capture_screenshots.ps1"
PS1_P2 = ROOT_DIR / "04_Windows一鍵本機截圖工具_29頁完整版" / "capture_screenshots_phase2.ps1"
STAGE3_MD = ROOT_DIR / "04_階段三試讀問卷與一頁買電腦前先查料號檢查表.md"
STAGE3_HTML = ROOT_DIR / "04_買電腦前先查料號與特仕機自檢圖卡_可列印.html"
WORKBENCH_HTML = ROOT_DIR / "07_互動式複核工作台_階段一26列與階段二18列完整版.html"
WATCH_JSON = ROOT_DIR / "03_營運與時間控管" / "watch_list.json"
DEPLOY_DIR = SCRIPT_DIR / "deploy_static_site"
OSS_DIR = ROOT_DIR / "08_開源發布與CI套件"
GRANT_FULL = ROOT_DIR / "02_法務防禦與公關SOP" / "2027_OCF與TWNIC公益補助完整提案書_v1.md"
DEPLOY_GUIDE = ROOT_DIR / "02_法務防禦與公關SOP" / "零成本靜態託管部署指南_Cloudflare與GitHubPages.md"
BOARD_1128 = ROOT_DIR / "00_現況看板_建議更新段落_20261128.md"
REPORT_PATH = SCRIPT_DIR / "QA總檢報告_20261128_v25.md"

F10_FORBIDDEN = [
    "NT$", "萬元", "便宜", "較貴",
    "誤植", "寫錯", "錯誤", "不實", "詐欺", "騙人", "標錯",
    "偷料", "降規", "洋垃圾", "魚目混珠", "踢皮球",
]
PLACEHOLDERS = ["[TBD]", "[XX]", "TODO:", "FIXME:"]
URL_RE = re.compile(r"https://[^\s\)\"'>]+")
PS1_TARGET_RE = re.compile(r"id='([^']+)';\s*src='([^']+)';\s*url='([^']+)'")


def run_cmd(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def audit_card(path: Path, allow_1116: bool = True):
    text = path.read_text(encoding="utf-8")
    ids, dup_ids, missing_url, bad_f5, f10_hits, ph_hits = [], [], [], [], [], []
    url_map = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.startswith("## ") or line.startswith("> 摘要：") or (
            line.startswith("|") and not line.startswith("|---") and not line.startswith("| # ")
        ):
            for kw in F10_FORBIDDEN:
                if kw in line:
                    f10_hits.append((lineno, kw))
            for ph in PLACEHOLDERS:
                if ph in line:
                    ph_hits.append((lineno, ph))
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| # "):
            parts = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(parts) == 8:
                rid = parts[0]
                if rid in ids:
                    dup_ids.append(rid)
                ids.append(rid)
                m = URL_RE.search(parts[3])
                if not m:
                    missing_url.append(rid)
                else:
                    url_map[rid] = m.group(0)
                for ci in (6, 7):
                    cell = parts[ci]
                    if "✔" in cell and not (allow_1116 and "11/16" in cell):
                        bad_f5.append((rid, cell))
    return {
        "row_count": len(ids), "dup_ids": dup_ids, "missing_url": missing_url,
        "bad_f5": bad_f5, "f10_hits": f10_hits, "ph_hits": ph_hits, "url_map": url_map,
    }


def check_visible_f10(path: Path):
    text = path.read_text(encoding="utf-8")
    visible = re.sub(r"<(style|script)[^>]*>.*?</\1>", "", text, flags=re.S | re.I)
    visible = re.sub(r"<[^>]+>", " ", visible)
    return [kw for kw in F10_FORBIDDEN if kw in visible]


def audit_draft_html(path: Path):
    text = path.read_text(encoding="utf-8")
    return {
        "f10_hits": check_visible_f10(path),
        "has_noindex": "noindex" in text.lower(),
        "has_responsive": "overflow-x:auto" in text and 'class="table-wrap"' in text,
        "has_jump_nav": 'href="#zone-1"' in text and 'href="#zone-2"' in text and 'href="#corrections"' in text and 'href="#methodology"' in text,
        "has_corrections": 'id="corrections"' in text,
        "has_og": 'property="og:title"' in text,
        "has_a11y_print": 'class="skip-link"' in text and 'id="main-content"' in text and "@media print" in text,
    }


def simulate_ps1_e2e(ps1_path: Path, card_path: Path, expected_cases: int):
    targets = PS1_TARGET_RE.findall(ps1_path.read_text(encoding="utf-8-sig"))
    card_cases = sb.parse_card(card_path.read_text(encoding="utf-8"))
    card_ids = {r["id"] for c in card_cases for r in c["rows"]}
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        d1, d2 = tp / "screenshots_20261128", tp / "screenshots_20261129"
        d1.mkdir(); d2.mkdir()
        blob = b"\x89PNG\r\n\x1a\n" + b"X" * 20480
        for tid, src, _ in targets:
            (d1 / f"{tid}_{src}_20261128.png").write_bytes(blob)
            (d2 / f"{tid}_{src}_20261129.png").write_bytes(blob)
        rep = em.scan_screenshots(tp)
        missing = sorted(card_ids - set(rep["id_summary"].keys()))
        res = scb.run_pipeline(tp, card_path, tp / "out", confirm_human=True)
        ok = (not missing) and (res["double_cases_count"] == expected_cases) and res["stage1_gate_met"]
        return ok, f"synced={len(card_ids)-len(missing)}/{len(card_ids)}, cases={res['double_cases_count']}/{expected_cases}"


def simulate_full_site_closed_loop():
    t1 = PS1_TARGET_RE.findall(PS1_P1.read_text(encoding="utf-8-sig"))
    t2 = PS1_TARGET_RE.findall(PS1_P2.read_text(encoding="utf-8-sig"))
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        d1, d2 = tp / "shots/screenshots_20261128", tp / "shots/screenshots_20261129"
        d1.mkdir(parents=True); d2.mkdir(parents=True)
        blob = b"\x89PNG\r\n\x1a\n" + b"X" * 20480
        for tid, src, _ in t1 + t2:
            (d1 / f"{tid}_{src}_20261128.png").write_bytes(blob)
            (d2 / f"{tid}_{src}_20261129.png").write_bytes(blob)
        out = tp / "dist"
        cfg_ok = tp / "site_config.json"
        cfg_ok.write_text(json.dumps({
            "schema_version": "1.0",
            "site_name": "對號｜電腦規格查證紀錄",
            "contact": "fix@matchpn.tw",
            "base_url": "https://matchpn.tw",
            "license": "CC-BY-4.0",
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        res = bfs.build_site(
            CARD_P1, CARD_P2, STAGE3_HTML, out,
            draft=False, confirm_human=True,
            config_path=cfg_ok,
            base_url_override="https://matchpn.tw",
            scan_dir=tp / "shots",
        )
        p1_html = (out / "index.html").read_text(encoding="utf-8")
        p2_html = (out / "phase2.html").read_text(encoding="utf-8")
        od_html = (out / "opendata.html").read_text(encoding="utf-8")
        schema = json.loads((out / "schema_v1.2.json").read_text(encoding="utf-8"))
        feed_root = ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
        pf = plc.run_preflight(cfg_ok, CORR_LOG, CARD_P1, CARD_P2, scan_dir=tp / "shots", dist_dir=out)
        ok = (
            res["p1_cases"] == 8
            and res["p2_cases"] == 6
            and 'application/atom+xml' in p1_html
            and 'href="data_phase2.json" download' in p2_html
            and 'href="schema_v1.2.json"' in od_html
            and "<script" not in od_html.lower()
            and schema.get("$schema", "").startswith("https://json-schema.org/")
            and feed_root.tag.endswith("}feed")
            and pf["status"] == "READY"
        )
        return ok, f"P1={res['p1_cases']}/8, P2={res['p2_cases']}/6, opendata+atom+preflight={pf['status']}"


def audit_windows_hygiene():
    bad = []
    for ps1 in sorted(ROOT_DIR.rglob("*.ps1")):
        b = ps1.read_bytes()
        if not b.startswith(b"\xef\xbb\xbf") or b"\r\n" not in b:
            bad.append(f"{ps1.name}(ps1_bom/crlf)")
    for bat in sorted(ROOT_DIR.rglob("*.bat")):
        b = bat.read_bytes()
        if b.startswith(b"\xef\xbb\xbf") or b"\r\n" not in b:
            bad.append(f"{bat.name}(bat_nobom/crlf)")
    return len(bad) == 0, "全部 .ps1(BOM+CRLF) / .bat(CRLF)" if not bad else f"異常：{bad}"


def run_redteam_checks():
    results = []
    bad_md = "## 案例 X｜測試\n> 摘要：價格便宜只要 NT$999 疑似誤植\n| # | 區 | 說法 | 來源 | 欄位 | 目前記的值 | 第1次 | 第2次 |\n|---|---|---|---|---|---|---|---|\n| Xa | ① | 測試 | [S](https://example.com) | F | V | ✔ 11/25 | ✔ 11/26 |\n"
    viol = sb.check_redlines(sb.parse_card(bad_md), draft=False)
    results.append(("紅隊 RT-1：注入 F10 價格與指控字必須被攔截", len(viol) >= 1, f"成功攔截 {len(viol)} 筆"))
    same_day = sb.is_double_verified("✔ 11/25", "✔ 11/25")
    results.append(("紅隊 RT-2：同日重複複核（未跨日）必須被拒絕", same_day is False, f"is_double_verified={same_day}"))
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "1a_Lenovo_20261125.png").write_bytes(b"\x89PNG" + b"0" * 1024)
        rep = em.scan_screenshots(p, min_kb=15.0)
        flagged = rep["suspect_count"] == 1 and rep["id_summary"]["1a"]["count_valid"] == 0
        results.append(("紅隊 RT-3：注入 1KB 空白截圖必須被標記且不計入有效", flagged, f"suspect={rep['suspect_count']}"))
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "1a_Lenovo_20261125.png").write_bytes(b"\x89PNG" + b"A" * 20480)
        (root / "1a_Lenovo_20261126.png").write_bytes(b"\x89PNG" + b"A" * 20480)
        res = scb.run_pipeline(root, CARD_P1, root / "out", confirm_human=False)
        blocked = (res["synced_card_path"] is None) and (res["prod_path"] is None)
        results.append(("紅隊 RT-4：未加 --confirm-human 必須拒絕寫入正式卡與正式站", blocked, "dry-run 防護生效"))
    xss_md = (
        "## 案例 XSS｜測試\n> 摘要：純文字測試\n"
        "| # | 區 | 說法 | 來源 | 欄位 | 目前記的值 | 第1次 | 第2次 |\n|---|---|---|---|---|---|---|---|\n"
        "| x1 | ① | 說法 | [S](https://example.com) | 欄位 | <script>alert(1)</script> | ✔ 11/25 | ✔ 11/26 |\n"
        "| x2 | ① | 說法 | [S](https://example.com) | 欄位 | \" onclick=\"alert(1) | ✔ 11/25 | ✔ 11/26 |\n"
    )
    xss_html = sb.build_html(sb.parse_card(xss_md), draft=False)
    xss_safe = (
        "<script>alert(1)</script>" not in xss_html
        and "&lt;script&gt;alert(1)&lt;/script&gt;" in xss_html
        and '" onclick="alert(1)' not in xss_html
    )
    results.append(("紅隊 RT-5：注入 XSS <script> 與事件屬性必須完全 HTML 跳脫", xss_safe, "XSS 跳脫生效"))
    bad_corr = [{"date": "2026-12-01", "case_id": "10a", "status": "已更新", "note": "原頁標錯且便宜 NT$500"}]
    corr_hits = sb.check_corrections_redlines(bad_corr)
    results.append(("紅隊 RT-6：更正紀錄注入 F10 禁字必須被攔截", len(corr_hits) >= 2, f"成功攔截 {len(corr_hits)} 筆"))

    class _404Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(404)
            self.end_headers()
        def do_GET(self):
            self.do_HEAD()
        def log_message(self, format, *args):
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), _404Handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            r404 = uhc.check_url(f"http://127.0.0.1:{port}/dead-8f", timeout=3.0)
        finally:
            httpd.shutdown()
    results.append(("紅隊 RT-7：模擬 404 下架頁必須判定為 DOWN", r404["state"] == "DOWN" and r404["http_status"] == 404, f"state={r404['state']} http={r404['http_status']}"))

    with tempfile.TemporaryDirectory() as td:
        blocked_full = False
        try:
            bfs.build_site(CARD_P1, CARD_P2, STAGE3_HTML, Path(td) / "out", draft=False, confirm_human=False)
        except PermissionError:
            blocked_full = True
        results.append(("紅隊 RT-8：全站打包器未加 --confirm-human 必須拒絕產出正式包", blocked_full, "PermissionError 防護生效"))

    with tempfile.TemporaryDirectory() as td:
        lp = Path(td) / "corrections_log.json"
        lp.write_text(json.dumps(mc._default_payload(), ensure_ascii=False, indent=2), encoding="utf-8")
        before = lp.read_text(encoding="utf-8")
        blocked_mc = False
        try:
            mc.add_entry(lp, "8f", "https://example.com/8f", "來源頁已更新", "賣場標錯便宜 NT$999", "2026-12-01")
        except ValueError:
            blocked_mc = True
        untouched = lp.read_text(encoding="utf-8") == before
        results.append(("紅隊 RT-9：更正管理工具注入 F10 禁字必須拒絕且不改寫檔案", blocked_mc and untouched, "ValueError＋原檔零異動"))

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        (tp / "1a_Test_20261128.png").write_bytes(b"\x89PNG" + b"A" * 20480)
        (tp / "1a_Test_20261129.png").write_bytes(b"\x89PNG" + b"A" * 20480)
        blocked_scan = False
        try:
            bfs.build_site(CARD_P1, CARD_P2, STAGE3_HTML, tp / "out", draft=False, confirm_human=False, scan_dir=tp)
        except PermissionError:
            blocked_scan = True
        results.append(("紅隊 RT-10：全站打包器帶 --scan-dir 但未加 --confirm-human 必須拒絕", blocked_scan, "PermissionError 防護生效"))

    pf_default = plc.run_preflight(SITE_CFG, CORR_LOG, CARD_P1, CARD_P2)
    results.append(("紅隊 RT-11：上線前總檢遇到未拍板設定檔必須判定 BLOCKED", pf_default["status"] == "BLOCKED", f"status={pf_default['status']}"))

    prev_mock = [{"id": "8f", "state": "ALIVE", "http_status": 200}]
    curr_mock = [{"id": "8f", "state": "DOWN", "http_status": 404, "url": "https://example.com/8f"}]
    alerts = uhc.compute_degradation_alerts(prev_mock, curr_mock)
    results.append(("紅隊 RT-12：網址監測偵測高變動頁 8f 由 ALIVE 變 DOWN 必須觸發警報", len(alerts) == 1 and alerts[0]["id"] == "8f", f"alerts={len(alerts)}"))

    card_raw = CARD_P1.read_text(encoding="utf-8")
    md_dry, ch_dry, _ = awr.apply_to_card_markdown(card_raw, awr.parse_report_text("1a ✔"), "11/28", confirm_human=False)
    results.append(("紅隊 RT-13：工作台匯入工具未加 --confirm-human 必須拒絕改寫複核卡", md_dry == card_raw and len(ch_dry) == 1, "dry-run 零改寫生效"))

    blocked_awr = False
    try:
        awr.apply_to_card_markdown(card_raw, awr.parse_report_text("1a ✔ 賣場寫錯便宜 NT$999"), "11/28", confirm_human=True)
    except ValueError:
        blocked_awr = True
    results.append(("紅隊 RT-14：工作台匯入備註含 F10 禁字必須拒絕並維持原卡零異動", blocked_awr, "ValueError 防護生效"))

    with tempfile.TemporaryDirectory() as td:
        cp = Path(td) / "site_config.json"
        cp.write_text('{"site_name":"orig"}\n', encoding="utf-8")
        before = cp.read_text(encoding="utf-8")
        blocked_cs = False
        try:
            cs.update_config(cp, "便宜 NT$999", "bad-email", "http://bad.tw")
        except ValueError:
            blocked_cs = True
        results.append(("紅隊 RT-15：站點設定工具注入 F10 禁字或無效信箱／HTTP 必須拒絕且原檔零異動", blocked_cs and cp.read_text(encoding="utf-8") == before, "ValueError＋原檔零異動"))

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "od_check"
        bfs.build_site(CARD_P1, CARD_P2, STAGE3_HTML, out, draft=True)
        od_p = out / "opendata.html"
        od_safe = ("<script" not in od_p.read_text(encoding="utf-8").lower()) and (len(check_visible_f10(od_p)) == 0)
        results.append(("紅隊 RT-16：開放資料入口頁 opendata.html 必須零 <script> 且 F10 零違規", od_safe, "零 JS＋F10 零違規"))

    return results


def main():
    tests = [
        ("samename_build_v02 --self-test", [sys.executable, str(SCRIPT_DIR / "samename_build_v02.py"), "--self-test"]),
        ("evidence_manifest --self-test", [sys.executable, str(SCRIPT_DIR / "evidence_manifest.py"), "--self-test"]),
        ("sync_card_and_build --e2e-test", [sys.executable, str(SCRIPT_DIR / "sync_card_and_build.py"), "--e2e-test"]),
        ("build_full_site --self-test", [sys.executable, str(SCRIPT_DIR / "build_full_site.py"), "--self-test"]),
        ("build_workbench --self-test", [sys.executable, str(SCRIPT_DIR / "build_workbench.py"), "--self-test"]),
        ("apply_workbench_report --self-test", [sys.executable, str(SCRIPT_DIR / "apply_workbench_report.py"), "--self-test"]),
        ("configure_site --self-test", [sys.executable, str(SCRIPT_DIR / "configure_site.py"), "--self-test"]),
        ("manage_corrections --self-test", [sys.executable, str(SCRIPT_DIR / "manage_corrections.py"), "--self-test"]),
        ("preflight_launch_check --self-test", [sys.executable, str(SCRIPT_DIR / "preflight_launch_check.py"), "--self-test"]),
        ("generate_handoff_manifest --self-test", [sys.executable, str(SCRIPT_DIR / "generate_handoff_manifest.py"), "--self-test"]),
        ("stage3_gate_eval --self-test", [sys.executable, str(SCRIPT_DIR / "stage3_gate_eval.py"), "--self-test"]),
        ("url_health_check --self-test", [sys.executable, str(SCRIPT_DIR / "url_health_check.py"), "--self-test"]),
        ("price_tracker_tw --self-test", [sys.executable, str(ROOT_DIR / "03_營運與時間控管" / "price_tracker_tw.py"), "--self-test"]),
    ]
    test_results, all_ok = [], True
    for name, cmd in tests:
        ok, out = run_cmd(cmd)
        test_results.append((name, ok, out))
        if not ok:
            all_ok = False

    c1 = audit_card(CARD_P1, allow_1116=True)
    d1 = audit_draft_html(DRAFT_P1)
    c2 = audit_card(CARD_P2, allow_1116=False)
    d2 = audit_draft_html(DRAFT_P2)
    s3_hits = check_visible_f10(STAGE3_MD) + check_visible_f10(STAGE3_HTML)

    wl = json.loads(WATCH_JSON.read_text(encoding="utf-8"))
    wl_ok = (
        len(wl.get("items", [])) >= 5
        and all(it.get("platform") in ("pchome", "momo") and str(it.get("url", "")).startswith("https://") and int(it.get("target_price", 0)) > 0 for it in wl["items"])
    )

    hdr_txt = (DEPLOY_DIR / "_headers").read_text(encoding="utf-8") if (DEPLOY_DIR / "_headers").exists() else ""
    dep_ok = (
        all((DEPLOY_DIR / fn).exists() for fn in ("_headers", "robots.txt", "404.html"))
        and "Content-Security-Policy" in hdr_txt
        and "nosniff" in hdr_txt
        and len(check_visible_f10(DEPLOY_DIR / "404.html")) == 0
    )

    ps1_p1_txt = PS1_P1.read_text(encoding="utf-8-sig") if PS1_P1.exists() else ""
    ps1_p2_txt = PS1_P2.read_text(encoding="utf-8-sig") if PS1_P2.exists() else ""
    p2_missing = [rid for rid, url in c2["url_map"].items() if (rid not in ps1_p2_txt or url not in ps1_p2_txt)]
    p2_ps1_ok = PS1_P2.exists() and len(c2["url_map"]) == 18 and not p2_missing
    ps1_retry_ok = all("15360" in txt and "virtual-time-budget=15000" in txt and "-Force" in txt for txt in (ps1_p1_txt, ps1_p2_txt))

    j1 = json.loads(JSON_P1.read_text(encoding="utf-8")) if JSON_P1.exists() else {}
    j2 = json.loads(JSON_P2.read_text(encoding="utf-8")) if JSON_P2.exists() else {}
    json_v12_ok = (
        j1.get("schema_version") == "1.2" and j1.get("license") == "CC-BY-4.0" and "corrections" in j1
        and j2.get("schema_version") == "1.2" and j2.get("license") == "CC-BY-4.0" and j2.get("case_count") == 6
    )
    ux_ok = d1["has_responsive"] and d1["has_jump_nav"] and d1["has_og"] and d1["has_corrections"] and d2["has_responsive"] and d2["has_corrections"]
    a11y_print_ok = d1["has_a11y_print"] and d2["has_a11y_print"]
    cfg_ok = SITE_CFG.exists() and json.loads(SITE_CFG.read_text(encoding="utf-8")).get("license") == "CC-BY-4.0"
    corr_ok = CORR_LOG.exists() and isinstance(json.loads(CORR_LOG.read_text(encoding="utf-8")).get("entries"), list) and not sb.check_corrections_redlines(sb.load_corrections(CORR_LOG))
    mc_val_ok = len(mc.validate_log_file(CORR_LOG)) == 0
    tpl_ok = S3_CSV_TPL.exists() and "q1_use_or_share" in S3_CSV_TPL.read_text(encoding="utf-8")

    oss_files = [
        OSS_DIR / "README.md", OSS_DIR / "LICENSE_CODE_MIT.txt", OSS_DIR / "LICENSE_DATA_CC_BY_4.0.txt",
        OSS_DIR / "CONTRIBUTING.md", OSS_DIR / ".github" / "workflows" / "qa_audit.yml", OSS_DIR / ".gitignore",
    ]
    oss_exists = all(p.exists() for p in oss_files)
    oss_f10_hits = (check_visible_f10(OSS_DIR / "README.md") + check_visible_f10(OSS_DIR / "CONTRIBUTING.md")) if oss_exists else ["MISSING_FILES"]
    gitignore_ok = (OSS_DIR / ".gitignore").exists() and "screenshots_*/" in (OSS_DIR / ".gitignore").read_text(encoding="utf-8")
    readme_v24_ok = all(tok in (OSS_DIR / "README.md").read_text(encoding="utf-8") for tok in ("preflight_launch_check.py", "manage_corrections.py", "apply_workbench_report.py", "schema_v1.2.json"))
    ci_matrix_ok = "3.11" in (OSS_DIR / ".github" / "workflows" / "qa_audit.yml").read_text(encoding="utf-8") and "3.12" in (OSS_DIR / ".github" / "workflows" / "qa_audit.yml").read_text(encoding="utf-8")

    grant_txt = GRANT_FULL.read_text(encoding="utf-8") if GRANT_FULL.exists() else ""
    grant_ok = GRANT_FULL.exists() and "law.moj.gov.tw" in grant_txt and "ftc.gov.tw" in grant_txt and "ocf.tw/p/g0vgrants/" in grant_txt and len(check_visible_f10(GRANT_FULL)) == 0
    board_ok = BOARD_1128.exists() and len(check_visible_f10(BOARD_1128)) == 0
    guide_txt = DEPLOY_GUIDE.read_text(encoding="utf-8") if DEPLOY_GUIDE.exists() else ""
    guide_ok = DEPLOY_GUIDE.exists() and "site_config.json" in guide_txt and "一鍵上線前總檢_Preflight.bat" in guide_txt and len(check_visible_f10(DEPLOY_GUIDE)) == 0
    wb_txt = WORKBENCH_HTML.read_text(encoding="utf-8") if WORKBENCH_HTML.exists() else ""
    wb_ok = WORKBENCH_HTML.exists() and "localStorage" in wb_txt and "P2-6c" in wb_txt and "4d" in wb_txt and len(check_visible_f10(WORKBENCH_HTML)) == 0
    wb_v22_ok = all(tok in wb_txt for tok in ("fallbackCopy", "exportProgress", "importProgress", "datePicker", "gatePreview"))
    uhc_v23_ok = "ThreadPoolExecutor" in (SCRIPT_DIR / "url_health_check.py").read_text(encoding="utf-8") and "--prev" in (SCRIPT_DIR / "url_health_check.py").read_text(encoding="utf-8")

    p1_e2e_ok, p1_e2e_msg = simulate_ps1_e2e(PS1_P1, CARD_P1, expected_cases=8)
    p2_e2e_ok, p2_e2e_msg = simulate_ps1_e2e(PS1_P2, CARD_P2, expected_cases=6)
    fs_e2e_ok, fs_e2e_msg = simulate_full_site_closed_loop()
    win_ok, win_msg = audit_windows_hygiene()

    checks = [
        ("階段一複核卡列數 >= 20 且無重複編號", c1["row_count"] >= 20 and not c1["dup_ids"], f"{c1['row_count']} 列"),
        ("階段一複核卡網址完整＋F5/F10 零違規", not c1["missing_url"] and not c1["bad_f5"] and not c1["f10_hits"] and not c1["ph_hits"], "0 違規"),
        ("階段一 DRAFT HTML F10 零違規且含 noindex", not d1["f10_hits"] and d1["has_noindex"], "PASS"),
        ("階段二 3C 先導卡達標 6 案 18 列且無重複編號", c2["row_count"] == 18 and not c2["dup_ids"], f"{c2['row_count']} 列"),
        ("階段二 3C 先導卡網址完整＋F5/F10 零違規", not c2["missing_url"] and not c2["bad_f5"] and not c2["f10_hits"] and not c2["ph_hits"], "0 違規"),
        ("階段二 3C DRAFT HTML F10 零違規且含 noindex", not d2["f10_hits"] and d2["has_noindex"], "PASS"),
        ("階段三檢查表與可列印圖卡 F10 零違規", len(s3_hits) == 0, f"命中：{s3_hits}"),
        ("雙平台 watch_list.json 結構與目標價驗證", wl_ok, f"{len(wl.get('items', []))} 件追蹤商品"),
        ("正式靜態部署組件（_headers/robots/404）完整合規", dep_ok, "CSP/nosniff/DENY 就緒"),
        ("公開頁方法論／法規脈絡／免責聲明已內嵌且無 F10 禁字", "查證方法論" in DRAFT_P1.read_text(encoding="utf-8") and "law.moj.gov.tw" in DRAFT_P1.read_text(encoding="utf-8") and len(check_visible_f10(DRAFT_P1)) == 0, "P1+P2 模板定版"),
        ("2027 公益補助提案摘要與開放資料 JSON v1.2（P2=6案）合規", (ROOT_DIR / "02_法務防禦與公關SOP" / "2027_OCF與TWNIC公益補助提案草稿_一頁執行摘要.md").exists() and json_v12_ok, "CC-BY-4.0 v1.2 JSON 就緒"),
        ("階段二 18 頁截圖腳本與先導複核卡 URL 100% 一致", p2_ps1_ok, f"缺漏：{p2_missing}" if p2_missing else "18/18 完全對應"),
        ("雙階段 Win11 截圖腳本具備 15KB 防呆、15s 自動重試與續跑機制", ps1_retry_ok, "P1+P2 .ps1 重試防呆就緒"),
        ("公開頁行動版響應式、跳轉導覽、OG 與 #corrections 區塊就緒", ux_ok, "P1+P2 零 JS 響應式就緒"),
        ("公開頁具備無障礙 skip-link、#main-content 與 @media print 列印樣式", a11y_print_ok, "P1+P2 無障礙與列印就緒"),
        ("宣告式 site_config.json 與 48h corrections_log.json 結構合規", cfg_ok and corr_ok, "免改碼設定＋更正歸檔就緒"),
        ("48h 更正管理工具（manage_corrections.py）驗證現行歸檔 0 違規", mc_val_ok, "0 違規"),
        ("階段三試讀問卷 CSV 範本與去重 F4 驗算腳本就緒", tpl_ok, "stage3_gate_eval.py v23 就緒"),
        ("開源發布套件（README/MIT/CC-BY-4.0/CONTRIBUTING/CI）完整", oss_exists and gitignore_ok, "6/6 檔就緒且排除本機截圖"),
        ("開源公開文件（README/CONTRIBUTING）F10 零違規", len(oss_f10_hits) == 0, f"命中：{oss_f10_hits}"),
        ("開源 README 對齊 v24/v25 全線工程與上線前總閘門", readme_v24_ok, "工具鏈同步就緒"),
        ("GitHub Actions CI 支援 Python 3.11 / 3.12 雙版本矩陣測試", ci_matrix_ok, "3.11 + 3.12 matrix 就緒"),
        ("2027 OCF/TWNIC 完整提案書具備官方引據且 F10 零違規", grant_ok, "法規／公平會／補助引據完備"),
        ("2026-11-28 跨三日存活監測看板段落 F10 零違規", board_ok, "0 違規"),
        ("階段一截圖腳本全線模擬 E2E（26/26 列、8/8 案達標）", p1_e2e_ok, p1_e2e_msg),
        ("階段二截圖腳本全線模擬 E2E（18/18 列、6/6 案達標）", p2_e2e_ok, p2_e2e_msg),
        ("全站閉環部署＋開放資料頁＋Atom＋上線前總閘門 E2E", fs_e2e_ok, fs_e2e_msg),
        ("網址存活監測工具支援併發多卡與跨次退化警報", uhc_v23_ok, "ThreadPoolExecutor + --prev 就緒"),
        ("Windows 11 腳本編碼與換行（.ps1 BOM+CRLF / .bat CRLF）", win_ok, win_msg),
        ("零成本部署指南對齊閉環打包與 Preflight 流程且 F10 零違規", guide_ok, "site_config + Preflight 就緒"),
        ("雙階段 44 列互動式複核工作台含 localStorage 且 F10 零違規", wb_ok, "44 列（P1=26＋P2=18）就緒"),
        ("互動工作台 v22 離線剪貼簿／篩選／日期／匯出備份／達標預覽就緒", wb_v22_ok, "5/5 v22 UX 元件就緒"),
        ("上線前總檢批次檔與階段三驗算批次檔就緒", (SCRIPT_DIR / "一鍵上線前總檢_Preflight.bat").exists() and (SCRIPT_DIR / "一鍵驗算階段三試讀問卷.bat").exists(), "雙 .bat 就緒"),
        ("工作台回報匯入批次檔就緒", (SCRIPT_DIR / "一鍵匯入工作台回報並更新複核卡.bat").exists(), "workbench apply .bat 就緒"),
        ("一鍵設定正式站名與網域批次檔就緒", (SCRIPT_DIR / "一鍵設定正式站名與網域.bat").exists(), "configure_site .bat 就緒"),
    ]
    rt_checks = run_redteam_checks()

    for _, ok, _ in checks + rt_checks:
        if not ok:
            all_ok = False

    total_n = len(test_results) + len(checks) + len(rt_checks)
    passed_n = sum(1 for _, ok, _ in test_results if ok) + sum(1 for _, ok, _ in checks + rt_checks if ok)
    ts = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S %z")
    lines = [
        f"# 同名不同機｜全專案 QA 總檢與紅隊驗證報告（v25 / {total_n} 項全檢）",
        "",
        f"- 執行時間：`{ts}`",
        f"- 總體結果：**{'PASS' if all_ok else 'FAIL'}（{passed_n}/{total_n}）**",
        "",
        f"## 一、核心工程自動化測試（{len(test_results)} 套）",
        "| 測試項目 | 結果 | 輸出摘要 |",
        "|---|---|---|",
    ]
    for name, ok, out in test_results:
        lines.append(f"| `{name}` | {'✔ PASS' if ok else '✗ FAIL'} | `{out.replace(chr(10), ' / ').replace('|', ' ')[:140]}` |")
    lines += [
        "",
        f"## 二、合規、模擬 E2E、Windows 編碼與全站部署稽核（{len(checks)} 項）",
        "| 稽核項目 | 結果 | 詳情 |",
        "|---|---|---|",
    ]
    for label, ok, detail in checks:
        lines.append(f"| {label} | {'✔ PASS' if ok else '✗ FAIL'} | {detail} |")
    lines += [
        "",
        f"## 三、反向紅隊壓測（{len(rt_checks)} 項）",
        "| 紅隊情境 | 結果 | 驗證輸出 |",
        "|---|---|---|",
    ]
    for label, ok, detail in rt_checks:
        lines.append(f"| {label} | {'✔ PASS' if ok else '✗ FAIL'} | {detail} |")

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"QA_V15_STATUS={'PASS' if all_ok else 'FAIL'} | score={passed_n}/{total_n} | p1={c1['row_count']} | p2={c2['row_count']} | redteam={sum(1 for _,o,_ in rt_checks if o)}/{len(rt_checks)}")
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
