#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
preflight_launch_check.py — 正式上線前零失誤總閘門（v23）
- 零外部套件（Python 3 標準庫）
- 在將 dist_cloudflare/ 拖曳上線至 Cloudflare Pages / GitHub Pages 前，一次核對 5 大閘門：
  1. site_config.json 已填入正式名稱（不含「暫名」）、正式信箱（不含佔位符且含 @）與 https:// base_url
  2. corrections_log.json 結構與 F10 紅線 0 違規
  3. 階段一與階段二複核卡 F10 紅線 0 違規
  4. 本機截圖資料夾（--scan-dir）達成階段一 ≥6 案雙次跨日有效截圖且無疑似空白圖（<15 KB）
  5. 若提供 --dist-dir，驗證所有輸出檔 SHA-256 與 deploy_manifest_sha256.json 100% 吻合，且正式站 HTML 無 noindex 或待填佔位符
- 支援 --self-test。
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_full_site as bfs
import evidence_manifest as em
import manage_corrections as mc
import samename_build_v02 as sb


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_preflight(
    config_path: Path,
    corrections_path: Path,
    card_p1: Path,
    card_p2: Path,
    scan_dir: Path = None,
    dist_dir: Path = None,
    min_cases: int = 6,
) -> dict:
    checks = []

    # 1. site_config.json readiness
    cfg_issues = []
    if not config_path.exists():
        cfg_issues.append("找不到 site_config.json")
        cfg = {}
    else:
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        sn = str(cfg.get("site_name", "")).strip()
        ct = str(cfg.get("contact", "")).strip()
        bu = str(cfg.get("base_url", "")).strip()
        if not sn or "暫名" in sn or "[待" in sn:
            cfg_issues.append(f"site_name 尚未拍板正式名稱（目前：{sn!r}）")
        if not ct or "@" not in ct or "[待" in ct:
            cfg_issues.append(f"contact 尚未填入正式信箱（目前：{ct!r}）")
        if not bu.startswith("https://"):
            cfg_issues.append(f"base_url 須為 https:// 正式網域（目前：{bu!r}）")
    checks.append({"name": "site_config_ready", "ok": len(cfg_issues) == 0, "detail": "OK" if not cfg_issues else "；".join(cfg_issues)})

    # 2. corrections_log.json validation
    corr_errs = mc.validate_log_file(corrections_path) if corrections_path.exists() else ["找不到 corrections_log.json"]
    checks.append({"name": "corrections_log_valid", "ok": len(corr_errs) == 0, "detail": "0 違規" if not corr_errs else "；".join(corr_errs)})

    # 3. Cards F10 redline check
    c1 = sb.parse_card(card_p1.read_text(encoding="utf-8"))
    c2 = sb.parse_card(card_p2.read_text(encoding="utf-8"))
    f10 = sb.check_redlines(c1, draft=True) + sb.check_redlines(c2, draft=True)
    checks.append({"name": "cards_f10_clean", "ok": len(f10) == 0, "detail": "0 違規" if not f10 else f"命中 {len(f10)} 筆"})

    # 4. Screenshot gate check (if scan_dir provided)
    if scan_dir is not None:
        if not scan_dir.exists():
            checks.append({"name": "screenshots_gate", "ok": False, "detail": f"目錄不存在：{scan_dir}"})
        else:
            rep = em.scan_screenshots(scan_dir)
            p1_cases = [c for c in rep["qualifying_cases"] if not c.startswith("案例 P2-")]
            ok_shot = (len(p1_cases) >= min_cases) and (rep["suspect_count"] == 0)
            detail = f"階段一達標 {len(p1_cases)}/{min_cases} 案，總截圖 {rep['total_pngs']} 張，疑似空白 {rep['suspect_count']} 張"
            checks.append({"name": "screenshots_gate", "ok": ok_shot, "detail": detail})

    # 5. Built dist_dir integrity check (if dist_dir provided)
    if dist_dir is not None:
        dist_issues = []
        mf_path = dist_dir / "deploy_manifest_sha256.json"
        if not mf_path.exists():
            dist_issues.append("缺少 deploy_manifest_sha256.json")
        else:
            mf = json.loads(mf_path.read_text(encoding="utf-8"))
            if mf.get("mode") != "production":
                dist_issues.append(f"部署包模式為 {mf.get('mode')!r}，非 production")
            for fname, meta in mf.get("files", {}).items():
                fp = dist_dir / fname
                if not fp.exists():
                    dist_issues.append(f"缺檔：{fname}")
                elif sha256_file(fp) != meta.get("sha256"):
                    dist_issues.append(f"雜湊不符（檔案遭改動）：{fname}")
            for html_name in ("index.html", "phase2.html"):
                hp = dist_dir / html_name
                if hp.exists():
                    ht = hp.read_text(encoding="utf-8")
                    if "noindex" in ht.lower():
                        dist_issues.append(f"{html_name} 仍含 noindex")
                    if "[待填入" in ht:
                        dist_issues.append(f"{html_name} 仍含未填佔位符")
        checks.append({"name": "dist_integrity", "ok": len(dist_issues) == 0, "detail": "SHA-256 與正式站檢查通過" if not dist_issues else "；".join(dist_issues)})

    ready = all(c["ok"] for c in checks)
    return {"status": "READY" if ready else "BLOCKED", "ready": ready, "checks": checks}


def run_self_test():
    c1 = SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"
    c2 = SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"
    chk = ROOT_DIR / "04_買電腦前先查料號與特仕機自檢圖卡_可列印.html"
    corr = SCRIPT_DIR / "corrections_log.json"

    # 1) Default placeholder site_config.json MUST be blocked
    r_bad_cfg = run_preflight(SCRIPT_DIR / "site_config.json", corr, c1, c2)
    assert r_bad_cfg["status"] == "BLOCKED"

    # 2) Complete valid config + 6 qualifying P1 cases + unmodified prod dist MUST pass
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        cfg_ok = tp / "site_config.json"
        cfg_ok.write_text(json.dumps({
            "schema_version": "1.0",
            "site_name": "對號｜電腦規格查證紀錄",
            "contact": "fix@matchpn.tw",
            "base_url": "https://matchpn.tw",
            "license": "CC-BY-4.0",
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        d1, d2 = tp / "shots/screenshots_20261128", tp / "shots/screenshots_20261129"
        d1.mkdir(parents=True); d2.mkdir(parents=True)
        blob = b"\x89PNG\r\n\x1a\n" + b"X" * 20480
        for iid in ("1a", "1b", "2a", "2b", "4a", "4b", "6a", "6b", "8a", "8b", "10a", "10b"):
            (d1 / f"{iid}_Test_20261128.png").write_bytes(blob)
            (d2 / f"{iid}_Test_20261129.png").write_bytes(blob)

        dist = tp / "dist_cloudflare"
        bfs.build_site(
            c1, c2, chk, dist, draft=False, confirm_human=True,
            config_path=cfg_ok, corrections_path=corr, scan_dir=tp / "shots",
        )
        r_ok = run_preflight(cfg_ok, corr, c1, c2, scan_dir=tp / "shots", dist_dir=dist)
        assert r_ok["status"] == "READY", f"Expected READY, got {r_ok}"

        # 3) Tampering with index.html MUST be caught via SHA-256 mismatch
        (dist / "index.html").write_text("<!-- tampered -->", encoding="utf-8")
        r_tamper = run_preflight(cfg_ok, corr, c1, c2, scan_dir=tp / "shots", dist_dir=dist)
        assert r_tamper["status"] == "BLOCKED"
    print("PREFLIGHT_LAUNCH_CHECK_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="正式上線前零失誤總閘門檢核（v23）")
    ap.add_argument("--config", default=str(SCRIPT_DIR / "site_config.json"))
    ap.add_argument("--corrections", default=str(SCRIPT_DIR / "corrections_log.json"))
    ap.add_argument("--card-p1", default=str(SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"))
    ap.add_argument("--card-p2", default=str(SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"))
    ap.add_argument("--scan-dir", default="", help="本機截圖根目錄（選填）")
    ap.add_argument("--dist-dir", default="", help="已產出的 dist_cloudflare 目錄（選填）")
    ap.add_argument("--json", action="store_true", help="輸出 JSON 格式")
    ap.add_argument("--self-test", action="store_true", help="執行自動化自測")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    res = run_preflight(
        Path(args.config), Path(args.corrections), Path(args.card_p1), Path(args.card_p2),
        scan_dir=Path(args.scan_dir) if args.scan_dir else None,
        dist_dir=Path(args.dist_dir) if args.dist_dir else None,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"PREFLIGHT_STATUS={res['status']}")
        for c in res["checks"]:
            print(f"  [{'PASS' if c['ok'] else 'BLOCK'}] {c['name']}: {c['detail']}")
    if not res["ready"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
