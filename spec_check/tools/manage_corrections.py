#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
manage_corrections.py — 48 小時善意複核與更正歸檔 CLI 工具（v22）
- 零外部套件（Python 3 標準庫）
- 取代手改 corrections_log.json：寫入前自動執行 F10 紅線檢查、URL 格式驗證與狀態列舉驗證
- 支援 add / list / validate / --self-test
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

DEFAULT_LOG = SCRIPT_DIR / "corrections_log.json"
ALLOWED_STATUS = ("來源頁已更新", "條目暫時隱藏", "說明補充")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CASE_ID_RE = re.compile(r"^(?:P\d+-)?\d+[a-zA-Z]?$")


def _default_payload() -> dict:
    return {
        "schema_version": "1.0",
        "policy": "48 小時善意複核與更正歸檔機制：保留原查證日期，於確認來源頁已修正後新增條目於 entries 陣列（嚴守 F10 零價格、零指控字眼）。",
        "entry_schema": {
            "date": "YYYY-MM-DD",
            "case_id": "例如 10a",
            "source_url": "https://...",
            "status": "來源頁已更新 | 條目暫時隱藏 | 說明補充",
            "note": "客觀描述複查當日於原頁見得之最新文字",
        },
        "entries": [],
    }


def load_log(path: Path) -> dict:
    if not path.exists():
        return _default_payload()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("corrections_log.json 格式錯誤：缺少 entries 陣列")
    return data


def validate_entry(entry: dict) -> list:
    errors = []
    date_val = str(entry.get("date", "")).strip()
    if not DATE_RE.match(date_val):
        errors.append(f"date 格式須為 YYYY-MM-DD（收到：{date_val!r}）")

    case_id = str(entry.get("case_id", "")).strip()
    if not CASE_ID_RE.match(case_id):
        errors.append(f"case_id 格式不符（例如 10a 或 P2-1a，收到：{case_id!r}）")

    url = str(entry.get("source_url", "")).strip()
    if not url.startswith("https://"):
        errors.append(f"source_url 須為 https:// 公開網址（收到：{url!r}）")

    status = str(entry.get("status", "")).strip()
    if status not in ALLOWED_STATUS:
        errors.append(f"status 須為 {' / '.join(ALLOWED_STATUS)} 之一（收到：{status!r}）")

    note = str(entry.get("note", "")).strip()
    if len(note) < 4:
        errors.append("note 內容過短，請客觀描述複查當日於原頁見得之文字")

    f10_hits = sb.check_corrections_redlines([entry])
    for h in f10_hits:
        errors.append(f"F10 紅線攔截：{h}")
    return errors


def add_entry(path: Path, case_id: str, source_url: str, status: str, note: str, date_str: str = "") -> dict:
    eff_date = date_str.strip() or datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    entry = {
        "date": eff_date,
        "case_id": case_id.strip(),
        "source_url": source_url.strip(),
        "status": status.strip(),
        "note": note.strip(),
    }
    errors = validate_entry(entry)
    if errors:
        raise ValueError("；".join(errors))

    data = load_log(path)
    data["entries"].append(entry)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entry


def validate_log_file(path: Path) -> list:
    data = load_log(path)
    all_errors = []
    for idx, entry in enumerate(data["entries"], 1):
        for err in validate_entry(entry):
            all_errors.append(f"entries[{idx}]: {err}")
    return all_errors


def run_self_test():
    with tempfile.TemporaryDirectory() as td:
        log_path = Path(td) / "corrections_log.json"
        log_path.write_text(json.dumps(_default_payload(), ensure_ascii=False, indent=2), encoding="utf-8")

        # 1) Valid entry succeeds
        e = add_entry(
            log_path,
            case_id="10a",
            source_url="https://www.tk3c.com/product/271657",
            status="來源頁已更新",
            note="複查當日摘要欄位已調整為 180W，與詳細規格一致",
            date_str="2026-12-05",
        )
        assert e["case_id"] == "10a"
        assert validate_log_file(log_path) == []

        # 2) F10 forbidden word must be rejected without modifying file
        before = log_path.read_text(encoding="utf-8")
        blocked_f10 = False
        try:
            add_entry(
                log_path,
                case_id="8f",
                source_url="https://tw.buy.yahoo.com/gdsale/test-11768409.html",
                status="來源頁已更新",
                note="賣場寫錯價格便宜 NT$999",
                date_str="2026-12-06",
            )
        except ValueError:
            blocked_f10 = True
        assert blocked_f10, "Must reject F10 forbidden words!"
        assert log_path.read_text(encoding="utf-8") == before, "File must remain untouched on rejection!"

        # 3) Non-HTTPS URL or invalid status must be rejected
        blocked_url = False
        try:
            add_entry(
                log_path,
                case_id="P2-1a",
                source_url="http://insecure.example.com",
                status="說明補充",
                note="客觀補充說明文字",
                date_str="2026-12-06",
            )
        except ValueError:
            blocked_url = True
        assert blocked_url, "Must reject non-HTTPS URL!"
    print("MANAGE_CORRECTIONS_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="48 小時異議與來源頁更新歸檔管理工具（內建 F10 紅線防護）")
    ap.add_argument("--log", default=str(DEFAULT_LOG), help="corrections_log.json 路徑")
    ap.add_argument("--self-test", action="store_true", help="執行自動化自測")
    sub = ap.add_subparsers(dest="cmd")

    p_add = sub.add_parser("add", help="新增一筆 48 小時更正歸檔紀錄")
    p_add.add_argument("--case-id", required=True, help="條目編號（例如 10a、P2-1a）")
    p_add.add_argument("--url", required=True, help="來源頁 https:// 公開網址")
    p_add.add_argument("--status", required=True, choices=ALLOWED_STATUS, help="更正狀態")
    p_add.add_argument("--note", required=True, help="客觀描述複查當日於原頁見得之文字")
    p_add.add_argument("--date", default="", help="複查日期 YYYY-MM-DD（預設今日 +08:00）")

    sub.add_parser("list", help="列出所有已歸檔更正紀錄")
    sub.add_parser("validate", help="驗證 corrections_log.json 結構與 F10 合規性")

    args = ap.parse_args()
    if args.self_test:
        run_self_test()
        return

    log_path = Path(args.log)
    if args.cmd == "add":
        try:
            entry = add_entry(log_path, args.case_id, args.url, args.status, args.note, args.date)
            print(f"OK: 已寫入更正紀錄 [{entry['date']}] {entry['case_id']} ({entry['status']}) -> {log_path}")
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(2)
    elif args.cmd == "list":
        data = load_log(log_path)
        entries = data.get("entries", [])
        if not entries:
            print("（目前尚無更正歸檔紀錄）")
            return
        for idx, e in enumerate(entries, 1):
            print(f"{idx}. [{e.get('date')}] {e.get('case_id')} | {e.get('status')} | {e.get('note')} ({e.get('source_url')})")
    elif args.cmd == "validate":
        errs = validate_log_file(log_path)
        if errs:
            for err in errs:
                print(f"FAIL: {err}", file=sys.stderr)
            sys.exit(2)
        print(f"OK: {log_path} 驗證通過（共 {len(load_log(log_path)['entries'])} 筆紀錄，0 違規）")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
