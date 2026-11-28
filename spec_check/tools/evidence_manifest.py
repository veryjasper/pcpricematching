#!/usr/bin/env python3
"""
evidence_manifest.py — 本機截圖 SHA-256 證據保全與隔日雙次複核自動驗算工具（v18：非貪婪編號正則，支援含底線來源名與 P2-* 編號）
- 零外部套件（Python 3 標準庫）
- 自動掃描所有 screenshots_YYYYMMDD/*.png，計算 SHA-256 雜湊、檔案大小、辨識疑似空白/失敗圖（<15 KB）
- 支援 `1a_Lenovo_PSREF_20261128.png`、`8a_acer_Acer商城_20261128.png`、`P2-1a_Kingston官網_20261128.png` 等格式，準確萃取核心條目編號（`1a`/`8a`/`P2-1a`）
"""
import re
import sys
import json
import hashlib
import argparse
import tempfile
from pathlib import Path
from collections import defaultdict

# 非貪婪精準萃取核心編號（如 1a / 8f / 10c / P2-1a），允許來源名稱中出現底線
FNAME_RE = re.compile(r"^((?:P\d+-)?\d+[a-zA-Z]?)(?:_(.+))?_(\d{8})\.png$")
CASE_RE = re.compile(r"^((?:P\d+-)?\d+)")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_screenshots(root: Path, min_kb: float = 15.0):
    records = []
    by_id = defaultdict(list)
    for png in sorted(root.rglob("*.png")):
        m = FNAME_RE.match(png.name)
        if not m:
            continue
        item_id, source, dt = m.group(1), (m.group(2) or "unknown"), m.group(3)
        size_kb = round(png.stat().st_size / 1024.0, 1)
        digest = sha256_file(png)
        suspect = size_kb < min_kb
        rec = {
            "id": item_id,
            "case": "案例 " + CASE_RE.match(item_id).group(1) if CASE_RE.match(item_id) else "其他",
            "source": source,
            "date": dt,
            "filename": png.name,
            "rel_path": str(png.relative_to(root)),
            "size_kb": size_kb,
            "sha256": digest,
            "suspect_blank": suspect,
        }
        records.append(rec)
        by_id[item_id].append(rec)

    id_summary = {}
    case_verified_ids = defaultdict(list)
    for item_id, recs in sorted(by_id.items()):
        valid_dates = sorted({r["date"] for r in recs if not r["suspect_blank"]})
        double_ok = len(valid_dates) >= 2
        id_summary[item_id] = {
            "dates": valid_dates,
            "count_valid": len(valid_dates),
            "double_verified_files": double_ok,
            "suspects": [r["filename"] for r in recs if r["suspect_blank"]],
        }
        if double_ok:
            c_name = recs[0]["case"]
            case_verified_ids[c_name].append(item_id)

    qualifying_cases = sorted([c for c, ids in case_verified_ids.items() if len(ids) >= 2])
    return {
        "total_pngs": len(records),
        "suspect_count": sum(1 for r in records if r["suspect_blank"]),
        "qualifying_cases_count": len(qualifying_cases),
        "qualifying_cases": qualifying_cases,
        "id_summary": id_summary,
        "records": records,
    }


def write_outputs(report: dict, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "證據保全清冊_SHA256.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# 自動驗算本機截圖進度與證據清冊",
        "",
        f"- 掃描到有效命名 PNG 總數：**{report['total_pngs']} 張**（疑似空白／失敗 `<15 KB`：**{report['suspect_count']} 張**）",
        f"- 已達成「不同日期兩次截圖且每案例 ≥2 條」之案例數：**{report['qualifying_cases_count']} 個**（目標門檻：6 個）",
        f"- 達標案例清單：{', '.join(report['qualifying_cases']) if report['qualifying_cases'] else '（尚無，請於隔日執行第 2 次截圖）'}",
        "",
        "| 編號 | 有效截圖日期 | 跨日雙次達成 | 疑似異常檔 |",
        "|---|---|---|---|",
    ]
    for iid, info in report["id_summary"].items():
        mark = "✔ 達標" if info["double_verified_files"] else "⏳ 待補第 2 日"
        sus = ", ".join(info["suspects"]) if info["suspects"] else "—"
        lines.append(f"| `{iid}` | {', '.join(info['dates']) or '無'} | {mark} | {sus} |")
    (out_dir / "給Claude的自動驗算進度報告.md").write_text("\n".join(lines), encoding="utf-8")


def run_self_test():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "screenshots_20261125").mkdir()
        (p / "screenshots_20261126").mkdir()
        blob = b"X" * 20000
        for name in [
            "1a_Lenovo_PSREF_20261125.png", "1b_Lenovo_PSREF_20261125.png", "8f_Yahoo_20261125.png",
            "P2-1a_Kingston官網_20261125.png", "P2-1b_TomsHardware_20261125.png",
        ]:
            (p / "screenshots_20261125" / name).write_bytes(blob)
        for name in [
            "1a_Lenovo_PSREF_20261126.png", "1b_Lenovo_PSREF_20261126.png",
            "P2-1a_Kingston官網_20261126.png", "P2-1b_TomsHardware_20261126.png",
        ]:
            (p / "screenshots_20261126" / name).write_bytes(blob)
        (p / "screenshots_20261125" / "5a_欣亞_20261125.png").write_bytes(b"tiny")  # suspect blank
        rep = scan_screenshots(p)
        assert rep["total_pngs"] == 10, f"Expected 10, got {rep['total_pngs']}"
        assert "1a" in rep["id_summary"] and "1b" in rep["id_summary"], "Underscore in source must NOT corrupt ID!"
        assert rep["suspect_count"] == 1
        assert rep["qualifying_cases"] == ["案例 1", "案例 P2-1"], f"Got {rep['qualifying_cases']}"
        write_outputs(rep, p / "out")
        assert (p / "out/證據保全清冊_SHA256.json").exists()
        assert (p / "out/給Claude的自動驗算進度報告.md").exists()
    print("MANIFEST_SELF_TEST_PASSED_P1_P2_UNDERSCORE_SAFE")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scan_dir", nargs="?", default=".", help="包含 screenshots_YYYYMMDD 的資料夾")
    ap.add_argument("-o", "--out-dir", default="evidence_out", help="清冊輸出資料夾")
    ap.add_argument("--self-test", action="store_true", help="執行自動化測試")
    args = ap.parse_args()
    if args.self_test:
        run_self_test()
        return
    rep = scan_screenshots(Path(args.scan_dir))
    write_outputs(rep, Path(args.out_dir))
    print(f"OK: {rep['total_pngs']} PNGs scanned, {rep['qualifying_cases_count']} qualifying cases -> {args.out_dir}")


if __name__ == "__main__":
    main()
