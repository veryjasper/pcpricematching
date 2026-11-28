#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_card_and_build.py (v15 升級版)
端到端自動化管線：
  1. 呼叫 evidence_manifest.py 掃描本機截圖資料夾（支援階段一與階段二 P2-* 編號）。
  2. 嚴格遵守 F5 規則 1：預設為 dry-run，唯有加上 --confirm-human 才寫入複核卡與正式站。
  3. 自動讀取 site_config.json 與 corrections_log.json（支援 CLI --site-name / --contact / --base-url 覆寫）。
  4. 正式建置時自動打包 _headers / robots.txt / 404.html，且若提供 base_url 則自動產出 sitemap.xml 與 Sitemap 指示。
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

import evidence_manifest as em
import samename_build_v02 as sb

DATE_IN_CELL_RE = re.compile(r"(\d{1,2})/(\d{1,2})")


def yyyymmdd_to_mmdd(dt: str) -> str:
    return f"{int(dt[4:6])}/{int(dt[6:8])}"


def extract_existing_mmdd(cell: str) -> str | None:
    if "✔" not in cell:
        return None
    m = DATE_IN_CELL_RE.search(cell)
    if not m:
        return None
    return f"{int(m.group(1))}/{int(m.group(2))}"


def sync_card_markdown(md_text: str, id_summary: dict, confirm_human: bool):
    lines = md_text.splitlines()
    out_lines = []
    changes = []

    for line in lines:
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| # "):
            parts = [p.strip() for p in line.strip().strip("|").split("|")]
            if len(parts) == 8:
                item_id = parts[0]
                if item_id in id_summary:
                    info = id_summary[item_id]
                    new_dates = [yyyymmdd_to_mmdd(d) for d in info["dates"]]
                    existing = []
                    for col_idx in (6, 7):
                        ex = extract_existing_mmdd(parts[col_idx])
                        if ex and ex not in existing:
                            existing.append(ex)

                    merged = list(existing)
                    for d in new_dates:
                        if d not in merged:
                            merged.append(d)

                    new_c1 = f"✔ {merged[0]}" if len(merged) >= 1 else parts[6]
                    new_c2 = f"✔ {merged[1]}" if len(merged) >= 2 else parts[7]

                    if (new_c1 != parts[6] or new_c2 != parts[7]) and len(merged) >= 1:
                        changes.append({
                            "id": item_id,
                            "before": (parts[6], parts[7]),
                            "after": (new_c1, new_c2),
                            "double_verified": len(merged) >= 2,
                        })
                        if confirm_human:
                            parts[6] = new_c1
                            parts[7] = new_c2
                            line = "| " + " | ".join(parts) + " |"
        out_lines.append(line)

    return "\n".join(out_lines) + "\n", changes


def write_sitemap_and_robots(out_dir: Path, base_url: str):
    clean_base = base_url.rstrip("/")
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{clean_base}/</loc><lastmod>{today}</lastmod></url>\n'
        f'  <url><loc>{clean_base}/data.json</loc><lastmod>{today}</lastmod></url>\n'
        '</urlset>\n'
    )
    (out_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (out_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {clean_base}/sitemap.xml\n",
        encoding="utf-8",
    )


def run_pipeline(
    scan_dir: Path,
    card_path: Path,
    out_dir: Path,
    confirm_human: bool,
    min_kb: float = 15.0,
    site_name: str = None,
    contact: str = None,
    base_url: str = None,
    config_path: Path = None,
    corrections_path: Path = None,
):
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = sb.load_site_config(config_path)
    corrections = sb.load_corrections(corrections_path)
    eff_site = site_name or cfg.get("site_name") or sb.SITE_NAME
    eff_contact = contact or cfg.get("contact") or sb.CONTACT
    eff_base_url = (base_url if base_url is not None else cfg.get("base_url", "")).strip()

    report = em.scan_screenshots(scan_dir, min_kb=min_kb)
    ev_dir = out_dir / "evidence_out"
    em.write_outputs(report, ev_dir)

    md_text = card_path.read_text(encoding="utf-8")
    updated_md, changes = sync_card_markdown(md_text, report["id_summary"], confirm_human=confirm_human)

    synced_card_path = out_dir / "同名不同機_複核卡_已同步.md"
    if confirm_human:
        synced_card_path.write_text(updated_md, encoding="utf-8")
        build_md = updated_md
    else:
        build_md = md_text

    cases = sb.parse_card(build_md)
    draft_violations = sb.check_redlines(cases, draft=True) + sb.check_corrections_redlines(corrections)
    if draft_violations:
        raise RuntimeError(f"F10 紅線檢查未通過：{draft_violations}")

    draft_html = sb.build_html(cases, draft=True, site_name=eff_site, contact=eff_contact, corrections=corrections)
    draft_path = out_dir / "index_DRAFT.html"
    draft_path.write_text(draft_html, encoding="utf-8")

    double_cases = []
    for c in cases:
        ok_rows = [r for r in c["rows"] if r["verified"]]
        if len(ok_rows) >= 2:
            double_cases.append((c["title"], len(ok_rows)))

    prod_path = out_dir / "index.html"
    prod_generated = False
    if confirm_human and len(double_cases) >= 1:
        prod_violations = sb.check_redlines(cases, draft=False) + sb.check_corrections_redlines(corrections)
        if prod_violations:
            raise RuntimeError(f"正式版 F10 紅線檢查未通過：{prod_violations}")
        prod_html = sb.build_html(cases, draft=False, site_name=eff_site, contact=eff_contact, corrections=corrections)
        prod_path.write_text(prod_html, encoding="utf-8")
        (out_dir / "data.json").write_text(
            json.dumps(
                sb.export_open_data_json(cases, draft=False, site_name=eff_site, corrections=corrections),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        dep_src = SCRIPT_DIR / "deploy_static_site"
        if dep_src.exists():
            for df in dep_src.iterdir():
                if df.is_file():
                    (out_dir / df.name).write_bytes(df.read_bytes())
        if eff_base_url.startswith("http"):
            write_sitemap_and_robots(out_dir, eff_base_url)
        prod_generated = True

    return {
        "total_pngs": report["total_pngs"],
        "suspect_count": report["suspect_count"],
        "changes": changes,
        "confirm_human": confirm_human,
        "double_cases_count": len(double_cases),
        "double_cases": double_cases,
        "stage1_gate_met": len(double_cases) >= 6,
        "draft_path": str(draft_path),
        "prod_path": str(prod_path) if prod_generated else None,
        "synced_card_path": str(synced_card_path) if confirm_human else None,
        "evidence_dir": str(ev_dir),
    }


def run_e2e_test():
    card_src = SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"
    if not card_src.exists():
        raise FileNotFoundError(f"找不到複核卡：{card_src}")

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        shot_d1 = root / "screenshots_20261125"
        shot_d2 = root / "screenshots_20261126"
        shot_d1.mkdir()
        shot_d2.mkdir()

        payload = b"\x89PNG\r\n\x1a\n" + b"A" * 24576
        day1_items = [
            "1a_Lenovo", "1b_Lenovo",
            "2a_燦坤", "2b_PChome", "2c_HP體驗店", "2d_momo",
            "4a_MSI", "4b_MSI", "4c_PChome",
            "6a_PChome", "6b_Acer",
            "8a_Acer", "8b_momo", "8d_Acer", "8e_PChome", "8f_Yahoo",
            "10a_燦坤", "10b_Acer", "10c_Yahoo",
        ]
        for stem in day1_items:
            (shot_d1 / f"{stem}_20261125.png").write_bytes(payload)
            (shot_d2 / f"{stem}_20261126.png").write_bytes(payload)

        out_dry = root / "out_dry"
        res_dry = run_pipeline(root, card_src, out_dry, confirm_human=False)
        assert res_dry["synced_card_path"] is None
        assert res_dry["prod_path"] is None
        assert len(res_dry["changes"]) >= 15
        assert (out_dry / "index_DRAFT.html").exists()

        out_prod = root / "out_prod"
        res_prod = run_pipeline(
            root, card_src, out_prod, confirm_human=True,
            site_name="對號｜電腦規格查證紀錄",
            contact="corrections@matchpn.tw",
            base_url="https://matchpn.tw",
        )
        assert res_prod["stage1_gate_met"]
        prod_html = Path(res_prod["prod_path"]).read_text(encoding="utf-8")
        assert "noindex" not in prod_html and "NT$" not in prod_html
        assert "對號｜電腦規格查證紀錄" in prod_html and "corrections@matchpn.tw" in prod_html
        assert 'id="corrections"' in prod_html
        assert (out_prod / "sitemap.xml").exists() and "https://matchpn.tw/data.json" in (out_prod / "sitemap.xml").read_text(encoding="utf-8")
        assert "Sitemap: https://matchpn.tw/sitemap.xml" in (out_prod / "robots.txt").read_text(encoding="utf-8")
        dj = json.loads((out_prod / "data.json").read_text(encoding="utf-8"))
        assert dj["schema_version"] == "1.2" and dj["license"] == "CC-BY-4.0" and dj["case_count"] >= 6

        print(
            f"E2E_PIPELINE_PASSED: pngs={res_prod['total_pngs']}, "
            f"synced_rows={len(res_prod['changes'])}, "
            f"double_verified_cases={res_prod['double_cases_count']}/6+, sitemap+config=OK"
        )


def main():
    ap = argparse.ArgumentParser(description="串接截圖證據清冊、複核卡同步與靜態頁建置")
    ap.add_argument("--scan-dir", default="..", help="包含 screenshots_YYYYMMDD 的資料夾")
    ap.add_argument(
        "--card",
        default=str(SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"),
        help="複核卡 Markdown 路徑",
    )
    ap.add_argument("-o", "--out-dir", default="build_out", help="輸出資料夾")
    ap.add_argument("--config", default="", help="site_config.json 路徑")
    ap.add_argument("--corrections", default="", help="corrections_log.json 路徑")
    ap.add_argument("--site-name", default="", help="覆寫網站名稱")
    ap.add_argument("--contact", default="", help="覆寫正式更正聯絡信箱")
    ap.add_argument("--base-url", default=None, help="覆寫正式網域（例如 https://matchpn.tw），設定後自動產出 sitemap.xml")
    ap.add_argument("--confirm-human", action="store_true", help="確認已由本人肉眼核對截圖（F5 規則 1）")
    ap.add_argument("--e2e-test", action="store_true", help="執行完整端到端自動化測試")
    args = ap.parse_args()

    if args.e2e_test:
        run_e2e_test()
        return

    res = run_pipeline(
        scan_dir=Path(args.scan_dir),
        card_path=Path(args.card),
        out_dir=Path(args.out_dir),
        confirm_human=args.confirm_human,
        site_name=args.site_name or None,
        contact=args.contact or None,
        base_url=args.base_url,
        config_path=Path(args.config) if args.config else None,
        corrections_path=Path(args.corrections) if args.corrections else None,
    )
    print(f"掃描 PNG 總數：{res['total_pngs']}（疑似空白：{res['suspect_count']}）")
    print(f"偵測到可更新列數：{len(res['changes'])}")
    print(f"雙重複核達標案例數：{res['double_cases_count']}（階段一閘門 >=6：{'✔ 已達標' if res['stage1_gate_met'] else '尚未達標'}）")
    print(f"預覽版輸出：{res['draft_path']}")
    if res["confirm_human"]:
        print(f"已同步複核卡：{res['synced_card_path']}")
        print(f"正式版輸出：{res['prod_path'] or '尚未產出（尚無雙重複核案例）'}")
    else:
        print("提示：目前為預覽模式（未改寫複核卡）。確認截圖無誤後，請加上 --confirm-human 正式建置 index.html。")


if __name__ == "__main__":
    main()
