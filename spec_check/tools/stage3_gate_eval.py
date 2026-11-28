#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stage3_gate_eval.py — 階段三（12/20）試讀問卷彙整與 F4 決策閘門自動驗算工具（v23）
- 零外部套件（Python 3 標準庫）
- 讀取試讀回覆 CSV（欄位：respondent_id, q1_use_or_share, q2_would_report, q3_preference, notes）
- v23 升級：
  * 自動排除重複 respondent_id（保留首次回覆並列出 duplicate_ids，防止樣本灌水）
  * 新增 --export-json 輸出結構化統計 JSON（供 2027 OCF/TWNIC 補助申請引用）
- 計算 F4 閘門指標：
  * 有效去重回覆數（目標 10–15 人）
  * Q1「會」或「可能會」比例與人數（門檻：>=50% 且在 >=10 人樣本下 >=5 人）
  * Q2 願意回報比例、Q3 偏好分布（真實案例 / 檢查表 / 兩者搭著看）
- 支援 --self-test。
"""
import argparse
import csv
import json
import tempfile
from collections import Counter
from pathlib import Path

POSITIVE_Q1 = {"會", "可能會", "yes", "maybe", "y"}
POSITIVE_Q2 = {"願意", "看情況", "yes", "maybe", "y"}


def evaluate_csv(csv_path: Path) -> dict:
    rows = []
    seen_ids = set()
    duplicate_ids = []
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rid = (r.get("respondent_id") or "").strip()
            q1 = (r.get("q1_use_or_share") or "").strip()
            if not rid or not q1:
                continue
            if rid in seen_ids:
                duplicate_ids.append(rid)
                continue
            seen_ids.add(rid)
            rows.append({
                "id": rid,
                "q1": q1,
                "q2": (r.get("q2_would_report") or "").strip(),
                "q3": (r.get("q3_preference") or "").strip(),
                "notes": (r.get("notes") or "").strip(),
            })

    total = len(rows)
    q1_pos = sum(1 for r in rows if r["q1"].lower() in POSITIVE_Q1)
    q2_pos = sum(1 for r in rows if r["q2"].lower() in POSITIVE_Q2)
    q1_rate = round((q1_pos / total) * 100, 1) if total else 0.0
    q2_rate = round((q2_pos / total) * 100, 1) if total else 0.0
    q3_counts = dict(Counter(r["q3"] for r in rows if r["q3"]))
    sample_ok = total >= 10
    gate_met = sample_ok and q1_pos >= 5 and q1_rate >= 50.0
    return {
        "total_responses": total,
        "duplicate_ids": duplicate_ids,
        "sample_target_met": sample_ok,
        "q1_positive_count": q1_pos,
        "q1_positive_rate": q1_rate,
        "q2_positive_count": q2_pos,
        "q2_positive_rate": q2_rate,
        "q3_distribution": q3_counts,
        "f4_gate_passed": gate_met,
    }


def render_report(res: dict) -> str:
    verdict = "✔ 通過 F4 決策閘門（可進入 2027 階段二與補助申請）" if res["f4_gate_passed"] else "⏳ 尚未達標（需達 ≥10 位試讀者且 ≥50% 會使用或轉傳）"
    q3_lines = "\n".join(f"- {k}：{v} 人" for k, v in sorted(res["q3_distribution"].items())) or "- （未填寫第 3 題）"
    dup_line = f"- 已自動排除重複填報 ID：`{', '.join(res['duplicate_ids'])}`\n" if res.get("duplicate_ids") else ""
    return (
        "# 階段三試讀問卷彙整與 F4 決策閘門評估報告\n\n"
        f"- 有效去重試讀人數：**{res['total_responses']} 人**（目標：10–15 人）\n"
        f"{dup_line}"
        f"- Q1 會用或轉傳人數：**{res['q1_positive_count']} 人（{res['q1_positive_rate']}%）**（門檻：≥5 人且 ≥50%）\n"
        f"- Q2 願意／視情況截圖回報：**{res['q2_positive_count']} 人（{res['q2_positive_rate']}%）**\n"
        f"- 決策閘門判定：**{verdict}**\n\n"
        "## Q3 實用度偏好分布\n"
        f"{q3_lines}\n"
    )


def run_self_test():
    with tempfile.TemporaryDirectory() as td:
        p_pass = Path(td) / "pass.csv"
        p_pass.write_text(
            "respondent_id,q1_use_or_share,q2_would_report,q3_preference,notes\n"
            + "".join(f"R{i},會,願意,兩者搭著看,ok\n" for i in range(1, 7))
            + "R1,會,願意,兩者搭著看,duplicate\n"
            + "".join(f"R{i},不會,不會,檢查表,ok\n" for i in range(7, 11)),
            encoding="utf-8",
        )
        r1 = evaluate_csv(p_pass)
        assert r1["total_responses"] == 10 and r1["duplicate_ids"] == ["R1"]
        assert r1["q1_positive_count"] == 6 and r1["f4_gate_passed"] is True

        p_fail = Path(td) / "fail.csv"
        p_fail.write_text(
            "respondent_id,q1_use_or_share,q2_would_report,q3_preference,notes\n"
            + "".join(f"R{i},會,願意,真實案例,\n" for i in range(1, 5))
            + "".join(f"R{i},不會,不會,檢查表,\n" for i in range(5, 11)),
            encoding="utf-8",
        )
        r2 = evaluate_csv(p_fail)
        assert r2["total_responses"] == 10 and r2["q1_positive_count"] == 4 and r2["f4_gate_passed"] is False
        assert "尚未達標" in render_report(r2)
    print("STAGE3_GATE_EVAL_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="階段三試讀問卷彙整與 F4 決策閘門計算（v23）")
    ap.add_argument("csv_file", nargs="?", help="試讀回覆 CSV 路徑")
    ap.add_argument("-o", "--output", default="", help="輸出 Markdown 報告路徑")
    ap.add_argument("--export-json", default="", help="同時輸出結構化 JSON 報告路徑")
    ap.add_argument("--self-test", action="store_true", help="執行自動化測試")
    args = ap.parse_args()
    if args.self_test:
        run_self_test()
        return
    if not args.csv_file:
        ap.error("請指定 CSV 檔案路徑，或使用 --self-test")
    res = evaluate_csv(Path(args.csv_file))
    md = render_report(res)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
    if args.export_json:
        Path(args.export_json).write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
