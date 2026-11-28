#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_workbench_report.py — 互動式複核工作台回報匯入與複核卡更新工具（v24）
- 零外部套件（Python 3 標準庫）
- 支援兩種工作台輸出格式：
  1. 一行回報文字（例如：`1a ✔、1b ✔、8f ✔ 仍為已停售、5a ✕ 打不開`）
  2. 工作台匯出的 JSON 備份檔（`workbench_progress_YYYYMMDD.json`）
- 嚴守 F5 規則 1 與 F10 零紅線字：
  * 預設為 dry-run，僅顯示預計變更；唯有加上 --confirm-human 才會寫入複核卡。
  * 同日重複的 ✔ 絕不寫入第 2 次欄（須隔日不同日期才會成為雙次確認）。
  * 備註若含 F10 價格或指控字眼，立即拒絕並維持原卡零異動。
- 支援 --self-test。
"""
import argparse
import json
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import samename_build_v02 as sb

ENTRY_RE = re.compile(r"^((?:P\d+-)?\d+[a-zA-Z]?)\s+([✔✗✕])(?:\s+(.*))?$")
DATE_TOKEN_RE = re.compile(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}/\d{1,2})")


def normalize_mmdd(date_str: str = "") -> str:
    s = (date_str or "").strip()
    if not s:
        now = datetime.now(timezone(timedelta(hours=8)))
        return f"{now.month}/{now.day}"
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if m_iso:
        return f"{int(m_iso.group(2))}/{int(m_iso.group(3))}"
    m_md = re.match(r"^(\d{1,2})/(\d{1,2})$", s)
    if m_md:
        return f"{int(m_md.group(1))}/{int(m_md.group(2))}"
    raise ValueError(f"不合法的日期格式（請用 YYYY-MM-DD 或 MM/DD）：{s!r}")


def parse_report_text(text: str) -> dict:
    parsed = {}
    chunks = [c.strip() for c in re.split(r"[、,\n;]+", text or "") if c.strip()]
    for ch in chunks:
        m = ENTRY_RE.match(ch)
        if not m:
            raise ValueError(f"無法解析工作台回報片段：{ch!r}")
        rid, mark, note = m.group(1), m.group(2), (m.group(3) or "").strip()
        parsed[rid] = {"mark": mark, "note": note}
    return parsed


def parse_report_json(json_path: Path) -> dict:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    state = raw.get("state", raw)
    if not isinstance(state, dict):
        raise ValueError("工作台 JSON 備份格式無效")
    parsed = {}
    for rid, info in state.items():
        if not isinstance(info, dict):
            continue
        mark = str(info.get("mark", "")).strip()
        note = str(info.get("note", "")).strip()
        if mark in ("✔", "✗", "✕"):
            parsed[str(rid).strip()] = {"mark": mark, "note": note}
    return parsed


def check_notes_f10(entries: dict) -> list:
    hits = []
    for rid, info in entries.items():
        note = info.get("note", "")
        if not note:
            continue
        for rname, pat in sb.REDLINE_RULES:
            m = pat.search(note)
            if m:
                hits.append(f"{rid} 備註命中 {rname}: {m.group(0)}")
    return hits


def _extract_date(cell: str) -> str:
    m = DATE_TOKEN_RE.search(cell or "")
    if not m:
        return ""
    return normalize_mmdd(m.group(1))


def apply_to_card_markdown(md_text: str, entries: dict, date_mmdd: str, confirm_human: bool) -> tuple:
    f10_hits = check_notes_f10(entries)
    if f10_hits:
        raise ValueError("工作台備註命中 F10 紅線：" + "；".join(f10_hits))

    lines = md_text.splitlines()
    out_lines = []
    changes = []
    skipped_same_day = []

    for line in lines:
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| # "):
            parts = [p.strip() for p in line.strip().strip("|").split("|")]
            if len(parts) == 8 and parts[0] in entries:
                rid = parts[0]
                mark = entries[rid]["mark"]
                note = entries[rid]["note"]
                token = f"{mark} {date_mmdd}" + (f"（{note}）" if note else "")

                c1, c2 = parts[6], parts[7]
                d1 = _extract_date(c1) if "✔" in c1 else ""
                d2 = _extract_date(c2) if "✔" in c2 else ""

                new_c1, new_c2 = c1, c2
                if mark == "✔":
                    if not c1:
                        new_c1 = token
                    elif d1 == date_mmdd or d2 == date_mmdd:
                        skipped_same_day.append(rid)
                    elif not c2:
                        new_c2 = token
                else:
                    if not c1:
                        new_c1 = token
                    elif not c2:
                        new_c2 = token

                if new_c1 != c1 or new_c2 != c2:
                    changes.append({"id": rid, "before": (c1, c2), "after": (new_c1, new_c2)})
                    if confirm_human:
                        parts[6], parts[7] = new_c1, new_c2
                        line = "| " + " | ".join(parts) + " |"
        out_lines.append(line)

    return "\n".join(out_lines) + "\n", changes, skipped_same_day


def run_self_test():
    sample = (
        "## 案例 T1｜測試機型\n"
        "> 摘要：於某日觀察不同料號規格不同。\n"
        "| # | 區 | 說法 | 來源 | 欄位 | 目前記的值 | 第1次 | 第2次 |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| 1a | ① | 說法A | [官網](https://example.com/a) | 面板 | IPS 300nits |  |  |\n"
        "| 1b | ① | 說法B | [官網](https://example.com/b) | 面板 | TN 250nits | ✔ 11/28 |  |\n"
    )
    # 1) Day 1 dry-run must not mutate
    entries_d1 = parse_report_text("1a ✔ 頁面一致、1b ✔")
    md_dry, ch_dry, skip_dry = apply_to_card_markdown(sample, entries_d1, "11/28", confirm_human=False)
    assert len(ch_dry) == 1 and ch_dry[0]["id"] == "1a"
    assert skip_dry == ["1b"], "Same-day duplicate ✔ must be skipped!"
    assert "✔ 11/28（頁面一致）" not in md_dry

    # 2) Day 1 confirmed write + Day 2 confirmed write achieves double verification
    md_d1, _, _ = apply_to_card_markdown(sample, entries_d1, "11/28", confirm_human=True)
    md_d2, ch_d2, _ = apply_to_card_markdown(md_d1, parse_report_text("1a ✔、1b ✔"), "11/29", confirm_human=True)
    assert len(ch_d2) == 2
    cases = sb.parse_card(md_d2)
    assert all(r["verified"] for r in cases[0]["rows"])

    # 3) F10 forbidden word in note must raise ValueError
    blocked_f10 = False
    try:
        apply_to_card_markdown(sample, parse_report_text("1a ✔ 賣場寫錯便宜 NT$999"), "11/28", confirm_human=True)
    except ValueError:
        blocked_f10 = True
    assert blocked_f10

    # 4) JSON backup import works
    with tempfile.TemporaryDirectory() as td:
        jp = Path(td) / "wb.json"
        jp.write_text(json.dumps({"state": {"1a": {"mark": "✔", "note": "已留存截圖"}}}, ensure_ascii=False), encoding="utf-8")
        pj = parse_report_json(jp)
        assert pj["1a"]["mark"] == "✔"
    print("APPLY_WORKBENCH_REPORT_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="將互動複核工作台回報安全套用至 Markdown 複核卡（v24）")
    ap.add_argument("--card", default=str(SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"), help="目標複核卡路徑")
    ap.add_argument("--report-text", default="", help="工作台複製的一行回報文字")
    ap.add_argument("--report-json", default="", help="工作台匯出的 JSON 備份檔路徑")
    ap.add_argument("--date", default="", help="核對日期（YYYY-MM-DD 或 MM/DD，預設今日 +08:00）")
    ap.add_argument("--confirm-human", action="store_true", help="確認由本人親眼核對並寫入複核卡（F5 規則 1）")
    ap.add_argument("--self-test", action="store_true", help="執行自動化自測")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return
    if not args.report_text and not args.report_json:
        ap.error("請提供 --report-text 或 --report-json，或使用 --self-test")

    entries = parse_report_json(Path(args.report_json)) if args.report_json else parse_report_text(args.report_text)
    mmdd = normalize_mmdd(args.date)
    card_path = Path(args.card)
    updated_md, changes, skipped = apply_to_card_markdown(
        card_path.read_text(encoding="utf-8"), entries, mmdd, confirm_human=args.confirm_human
    )
    if args.confirm_human and changes:
        card_path.write_text(updated_md, encoding="utf-8")
    print(f"WORKBENCH_APPLY: mode={'WRITE' if args.confirm_human else 'DRY-RUN'} changes={len(changes)} skipped_same_day={len(skipped)} date={mmdd}")
    for c in changes:
        print(f"  - {c['id']}: {c['before']} -> {c['after']}")


if __name__ == "__main__":
    main()
