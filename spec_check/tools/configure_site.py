#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
configure_site.py — site_config.json 安全互動與 CLI 設定工具（v25）
- 零外部套件（Python 3 標準庫）
- 取代手改 JSON：寫入前強制驗證正式名稱（無「暫名」／佔位符／F10 禁字）、合法信箱與 https:// 網域
- 內建兩組候選命名快選（對號 matchpn / 一字之差 onecharoff），並支援 --show 與 --self-test。
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import samename_build_v02 as sb

DEFAULT_CFG = SCRIPT_DIR / "site_config.json"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PRESETS = {
    "matchpn": ("對號｜電腦規格查證紀錄", "https://matchpn.tw"),
    "onecharoff": ("一字之差｜電腦規格查證紀錄", "https://onecharoff.tw"),
}


def validate_config_values(site_name: str, contact: str, base_url: str) -> list:
    errors = []
    sn = (site_name or "").strip()
    ct = (contact or "").strip()
    bu = (base_url or "").strip().rstrip("/")

    if not sn or "暫名" in sn or "[待" in sn:
        errors.append("site_name 須為已拍板之正式名稱（不得含「暫名」或待填佔位符）")
    for rname, pat in sb.REDLINE_RULES:
        m = pat.search(sn)
        if m:
            errors.append(f"site_name 命中 F10 {rname}：{m.group(0)}")
    if not EMAIL_RE.match(ct) or "[待" in ct:
        errors.append(f"contact 須為合法電子郵件信箱（收到：{ct!r}）")
    if not bu.startswith("https://") or len(bu) < 12 or " " in bu:
        errors.append(f"base_url 須為合法 https:// 網域（例如 https://matchpn.tw，收到：{bu!r}）")
    return errors


def update_config(cfg_path: Path, site_name: str, contact: str, base_url: str) -> dict:
    errors = validate_config_values(site_name, contact, base_url)
    if errors:
        raise ValueError("；".join(errors))

    existing = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    updated = {
        "schema_version": existing.get("schema_version", "1.0"),
        "site_name": site_name.strip(),
        "contact": contact.strip(),
        "base_url": base_url.strip().rstrip("/"),
        "license": "CC-BY-4.0",
        "note": existing.get(
            "note",
            "拍板正式名稱、聯絡信箱與自訂網域後，可直接透過 configure_site.py 更新本檔，免改 Python 程式碼。",
        ),
    }
    cfg_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return updated


def run_self_test():
    with tempfile.TemporaryDirectory() as td:
        cp = Path(td) / "site_config.json"
        initial = {"schema_version": "1.0", "site_name": "暫名", "contact": "[待填入]", "base_url": "", "license": "CC-BY-4.0"}
        cp.write_text(json.dumps(initial, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        before = cp.read_text(encoding="utf-8")

        # 1) Invalid inputs must be rejected without touching file
        for bad_args in [
            ("電腦規格（暫名）", "fix@matchpn.tw", "https://matchpn.tw"),
            ("便宜電腦NT$999", "fix@matchpn.tw", "https://matchpn.tw"),
            ("對號｜電腦規格查證紀錄", "not-an-email", "https://matchpn.tw"),
            ("對號｜電腦規格查證紀錄", "fix@matchpn.tw", "http://insecure.tw"),
        ]:
            blocked = False
            try:
                update_config(cp, *bad_args)
            except ValueError:
                blocked = True
            assert blocked, f"Should reject invalid config: {bad_args}"
            assert cp.read_text(encoding="utf-8") == before

        # 2) Valid config writes cleanly and trims trailing slash
        res = update_config(cp, "對號｜電腦規格查證紀錄", "fix@matchpn.tw", "https://matchpn.tw/")
        assert res["base_url"] == "https://matchpn.tw" and res["contact"] == "fix@matchpn.tw"
        reloaded = json.loads(cp.read_text(encoding="utf-8"))
        assert reloaded["site_name"] == "對號｜電腦規格查證紀錄"
    print("CONFIGURE_SITE_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="安全更新 site_config.json（內建 F10 與格式防呆）")
    ap.add_argument("--config", default=str(DEFAULT_CFG), help="site_config.json 路徑")
    ap.add_argument("--preset", choices=sorted(PRESETS.keys()), default="", help="套用候選命名預設（matchpn / onecharoff）")
    ap.add_argument("--site-name", default="", help="正式網站名稱")
    ap.add_argument("--contact", default="", help="正式聯絡信箱")
    ap.add_argument("--base-url", default="", help="正式 https:// 網域")
    ap.add_argument("--show", action="store_true", help="顯示目前設定內容")
    ap.add_argument("--self-test", action="store_true", help="執行自動化自測")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    cfg_path = Path(args.config)
    if args.show:
        print(cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else "{}")
        return

    sn = args.site_name
    bu = args.base_url
    if args.preset:
        p_name, p_url = PRESETS[args.preset]
        sn = sn or p_name
        bu = bu or p_url
    if not (sn and args.contact and bu):
        ap.error("請提供 --site-name（或 --preset）、--contact 與 --base-url，或使用 --show / --self-test")

    try:
        res = update_config(cfg_path, sn, args.contact, bu)
        print(f"OK: 已更新 {cfg_path} -> site_name={res['site_name']} | base_url={res['base_url']}")
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
